"""
AI Helper Docstring
Purpose: Shadowrun: Anarchy 2.0 Weapons & Spells card (mirroring p. 322). Renders Weapons with dynamically evaluated DV (`STR+X`) and four color-coded range pills (`Close / Short / Med / Long`), plus Spells with category, Instant/Sustained badge, threshold, and a play-time Sustaining toggle.
Interactions:
- `app.services.global_items_service.{list_weapons, list_spells}`: populates library pickers.
- `app.builders.shadowrun_anarchy`: provides `weapons`, `spells`, `sustained_spell_count`.
"""

from __future__ import annotations

import uuid

from nicegui import ui

from app.rule_systems import SheetStyle
from app.services.global_items_service import list_spells, list_weapons
from app.services.inventory_helpers import (
    adjust_weapon_ammo,
    reload_weapon_ammo,
)
from app.services.reorder_helpers import reorder_by_ordered_ids
from app.services.session import service_session
from app.ui.components.sheet.helpers import render_pm_adjuster
from app.ui.components.sheet.inventory_ui import (
    build_ammo_form_fields,
    build_container_select,
    render_ammo_inline,
    render_container_badge,
    render_container_move_button,
)
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    render_sort_menu,
    wire_sortable_list,
)
from app.ui.theme import DIALOG_CARD_STYLE, SHEET_CARD_CLASSES, notify_error

_RANGE_OPTIONS = ["OK", "Dis.", "—"]


def _range_badge_color(val: str) -> str:
    if val == "OK":
        return "green-8"
    if val.startswith("Dis"):
        return "amber-8"
    return "grey-9"


def _render_anarchy_weapons_spells(state, char_id, user, _save):
    """Render the Weapons & Spells card."""

    async def _delete_weapon(weapon_id: str):
        items = [w.model_dump() for w in state["cs"].weapons if w.id != weapon_id]
        await _save({"weapons": items})

    async def _ammo_delta(weapon_id: str, delta: int):
        w_dicts = [w.model_dump() for w in state["cs"].weapons]
        eq_dicts = [g.model_dump() for g in state["cs"].equipment]
        new_w, new_eq, notice = adjust_weapon_ammo(w_dicts, weapon_id, delta, reserve_items=eq_dicts)
        if notice:
            notify_error(notice)
            return
        await _save({"weapons": new_w, "equipment": new_eq})

    async def _ammo_reload(weapon_id: str):
        w_dicts = [w.model_dump() for w in state["cs"].weapons]
        eq_dicts = [g.model_dump() for g in state["cs"].equipment]
        new_w, new_eq, notice, changed = reload_weapon_ammo(w_dicts, weapon_id, reserve_items=eq_dicts)
        if not changed:
            if notice:
                notify_error(notice)
            return
        await _save({"weapons": new_w, "equipment": new_eq})
        if notice:
            notify_error(notice)

    async def _move_weapon_container(weapon_id: str, container_id: str | None):
        items = [w.model_dump() for w in state["cs"].weapons]
        for w in items:
            if w.get("id") == weapon_id:
                w["container_id"] = container_id
                break
        await _save({"weapons": items})

    async def _delete_spell(spell_id: str):
        items = [s.model_dump() for s in state["cs"].spells if s.id != spell_id]
        await _save({"spells": items})

    async def _toggle_sustained(spell_id: str, active: bool):
        items = [s.model_dump() for s in state["cs"].spells]
        for s in items:
            if s.get("id") == spell_id:
                s["sustained_active"] = bool(active)
                break
        await _save({"spells": items})

    async def _open_weapon_dialog(edit_id: str | None = None):
        cs = state["cs"]
        existing = next((w for w in cs.weapons if w.id == edit_id), None) if edit_id else None
        is_edit = existing is not None
        lib_rows = []
        if not is_edit:
            async with service_session() as session:
                lib_rows = await list_weapons(session, SheetStyle.SHADOWRUN_ANARCHY_2, owner_id=user.id)

        with ui.dialog() as dlg, ui.card().classes("w-full max-w-lg").style(DIALOG_CARD_STYLE + " max-height: 88vh; overflow-y: auto;"):
            ui.label("Edit Weapon" if is_edit else "Add Weapon").classes("text-lg font-bold text-white mb-2")
            lib_map = {r.name: r for r in lib_rows}
            lib_select = None
            if not is_edit:
                lib_select = ui.select(
                    options=["Custom…"] + list(lib_map.keys()),
                    value="Custom…",
                    with_input=True,
                    label="Pick from Library (optional)",
                ).props("dense outlined dark").classes("w-full")

            with ui.row().classes("w-full gap-2 mt-2"):
                name_in = ui.input("Weapon Name*", value=existing.name if existing else "").props("dense outlined dark").classes("flex-[2]")
                type_in = ui.select(
                    ["Weapon", "Spec. weapon", "Unarmed"],
                    value=existing.weapon_type if existing else "Weapon",
                    label="Class",
                ).props("dense outlined dark").classes("flex-1")

            with ui.row().classes("w-full gap-2 mt-2"):
                dv_in = ui.input("DV (e.g. 5, STR+1, WIL)", value=existing.dv if existing else "5").props("dense outlined dark").classes("flex-1")
                skill_in = ui.input("Skill", value=existing.skill if existing else "Ranged Weapons").props("dense outlined dark").classes("flex-1")
                qty_in = ui.number("Qty", value=existing.quantity if existing else 1, min=0, step=1).props("dense outlined dark").classes("w-20")

            ui.label("Range Bands (Close / Short / Medium / Long)").classes("text-xs text-gray-400 mt-2")
            with ui.row().classes("w-full gap-2"):
                r_close = ui.select(_RANGE_OPTIONS, value=existing.range_close if existing else "OK", label="Close").props("dense outlined dark").classes("flex-1")
                r_short = ui.select(_RANGE_OPTIONS, value=existing.range_short if existing else "OK", label="Short").props("dense outlined dark").classes("flex-1")
                r_med = ui.select(_RANGE_OPTIONS, value=existing.range_medium if existing else "Dis.", label="Med").props("dense outlined dark").classes("flex-1")
                r_long = ui.select(_RANGE_OPTIONS, value=existing.range_long if existing else "—", label="Long").props("dense outlined dark").classes("flex-1")

            notes_in = ui.input("Notes", value=existing.notes if existing else "").props("dense outlined dark").classes("w-full mt-2")

            container_sel = build_container_select(
                list(cs.inventory_containers or []),
                existing.container_id if existing else None,
                props="dense outlined dark",
                classes="w-full mt-2",
            )

            read_ammo = build_ammo_form_fields(
                existing.ammo if existing else None,
                [g.model_dump() for g in cs.equipment],
            )

            if lib_select is not None:
                def _apply_weapon(_=None):
                    row = lib_map.get(lib_select.value)
                    if row is None:
                        return
                    name_in.set_value(row.name)
                    type_in.set_value(row.type if row.type in {"Weapon", "Spec. weapon", "Unarmed"} else "Weapon")
                    dv_in.set_value(row.damage or "STR")
                    parts = [p.strip() for p in (row.range or "OK/—/—/—").split("/")]
                    while len(parts) < 4:
                        parts.append("—")
                    for widget, val in zip((r_close, r_short, r_med, r_long), parts):
                        norm = "—" if val in {"-", "–", "—"} else val
                        widget.set_value(norm if norm in _RANGE_OPTIONS else "—")
                    notes_in.set_value(row.description or row.notes or "")

                lib_select.on_value_change(_apply_weapon)

            async def _commit():
                nm = (name_in.value or "").strip()
                if not nm:
                    notify_error("Weapon name is required.")
                    return
                ammo_obj = read_ammo()
                chosen_cid = (
                    ((container_sel.value or "").strip() or None)
                    if container_sel is not None
                    else (existing.container_id if existing else None)
                )
                payload = {
                    "id": existing.id if existing else str(uuid.uuid4()),
                    "name": nm,
                    "weapon_type": type_in.value or "Weapon",
                    "dv": (dv_in.value or "STR").strip(),
                    "range_close": r_close.value or "—",
                    "range_short": r_short.value or "—",
                    "range_medium": r_med.value or "—",
                    "range_long": r_long.value or "—",
                    "skill": (skill_in.value or "Ranged Weapons").strip(),
                    "specialization": existing.specialization if existing else "",
                    "quantity": max(0, int(qty_in.value or 0)),
                    "ammo": ammo_obj.model_dump() if ammo_obj else None,
                    "container_id": chosen_cid,
                    "notes": (notes_in.value or "").strip(),
                    "is_custom": True if is_edit else (lib_select.value == "Custom…"),
                }
                items = [w.model_dump() for w in state["cs"].weapons]
                if is_edit:
                    items = [payload if w.get("id") == existing.id else w for w in items]
                else:
                    items.append(payload)
                await _save({"weapons": items})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Save" if is_edit else "Add", on_click=_commit).props("unelevated color=primary")
        dlg.open()

    async def _open_add_weapon():
        await _open_weapon_dialog(None)

    async def _open_add_spell():
        async with service_session() as session:
            lib_rows = await list_spells(session, SheetStyle.SHADOWRUN_ANARCHY_2, owner_id=user.id)

        with ui.dialog() as dlg, ui.card().classes("w-full max-w-lg").style(DIALOG_CARD_STYLE):
            ui.label("Add Spell (5,000¥)").classes("text-lg font-bold text-white mb-2")
            lib_map = {r.name: r for r in lib_rows}
            lib_select = ui.select(
                options=["Custom…"] + list(lib_map.keys()),
                value="Custom…",
                with_input=True,
                label="Pick from Spell Library (optional)",
            ).props("dense outlined dark").classes("w-full")

            with ui.row().classes("w-full gap-2 mt-2"):
                name_in = ui.input("Spell Name*").props("dense outlined dark").classes("flex-[2]")
                cat_in = ui.select(["Combat", "Detection", "Health", "Illusion", "Manipulation"], value="Combat", label="Category").props("dense outlined dark").classes("flex-1")

            with ui.row().classes("w-full gap-2 mt-2"):
                sub_in = ui.input("Subtype", placeholder="e.g. Direct / Indirect / Physical").props("dense outlined dark").classes("flex-1")
                dur_in = ui.select({"I": "Instant (I)", "S": "Sustained (S)"}, value="I", label="Duration").props("dense outlined dark").classes("flex-1")
                thr_in = ui.input("Threshold / Opposed", placeholder="e.g. 0, Area, WIL+CHA").props("dense outlined dark").classes("flex-1")

            notes_in = ui.textarea("Effect Notes").props("dense outlined dark autogrow").classes("w-full mt-2")

            def _apply_spell(_=None):
                row = lib_map.get(lib_select.value)
                if row is None:
                    return
                name_in.set_value(row.name)
                if row.school in {"Combat", "Detection", "Health", "Illusion", "Manipulation"}:
                    cat_in.set_value(row.school)
                sub_in.set_value(row.level or "")
                dur_in.set_value("S" if (row.duration or "").upper().startswith("S") else "I")
                thr_in.set_value(row.casting_time or "")
                notes_in.set_value(row.description or "")

            lib_select.on_value_change(_apply_spell)

            async def _commit():
                nm = (name_in.value or "").strip()
                if not nm:
                    notify_error("Spell name is required.")
                    return
                items = [s.model_dump() for s in state["cs"].spells]
                items.append({
                    "id": str(uuid.uuid4()),
                    "name": nm,
                    "category": cat_in.value or "Combat",
                    "subtype": (sub_in.value or "").strip(),
                    "duration": "S" if dur_in.value == "S" else "I",
                    "threshold": (thr_in.value or "").strip(),
                    "sustained_active": False,
                    "notes": (notes_in.value or "").strip(),
                    "is_custom": lib_select.value == "Custom…",
                })
                await _save({"spells": items})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Add", on_click=_commit).props("unelevated color=primary")
        dlg.open()

    @ui.refreshable
    def _section():
        vd = state["vd"]
        weapons = vd.get("weapons", [])
        spells = vd.get("spells", [])
        sustained_count = vd.get("sustained_spell_count", 0)
        containers = vd.get("inventory_containers", [])
        containers_by_id = {c["id"]: c for c in containers}
        reserve_by_id = {eq["id"]: eq for eq in vd.get("equipment", [])}

        with ui.card().classes(f"flex-1 min-w-[340px] {SHEET_CARD_CLASSES}"):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label("Weapons & Spells").classes("text-lg font-bold text-white")
                with ui.row().classes("gap-1"):
                    ui.button("Add Weapon", icon="add", on_click=_open_add_weapon).props("flat dense").classes("text-cyan-300 text-xs")
                    ui.button("Add Spell", icon="auto_fix_high", on_click=_open_add_spell).props("flat dense").classes("text-purple-300 text-xs")

            async def _reorder_weapons(new_ids: list[str]):
                cur_dicts = [w.model_dump() for w in state["cs"].weapons]
                await _save({"weapons": reorder_by_ordered_ids(cur_dicts, new_ids)})

            async def _sort_weapons_az():
                cur_dicts = [w.model_dump() for w in state["cs"].weapons]
                cur_dicts.sort(key=lambda d: (d.get("name") or "").lower())
                await _save({"weapons": cur_dicts})

            async def _reorder_spells(new_ids: list[str]):
                cur_dicts = [s.model_dump() for s in state["cs"].spells]
                await _save({"spells": reorder_by_ordered_ids(cur_dicts, new_ids)})

            async def _sort_spells(key_fn):
                cur_dicts = [s.model_dump() for s in state["cs"].spells]
                cur_dicts.sort(key=key_fn)
                await _save({"spells": cur_dicts})

            # Weapons
            with ui.row().classes("w-full items-center justify-between mb-1"):
                ui.label("WEAPONS").classes("text-xs font-bold tracking-wider text-cyan-400")
                if len(weapons) > 1:
                    render_sort_menu([("Name (A–Z)", _sort_weapons_az)], tooltip="Sort weapons")
            if not weapons:
                ui.label("No weapons equipped.").classes("text-xs text-gray-500 italic")
            else:
                weapons_col = ui.column().classes("w-full gap-0")
                weapon_el_map: dict[int, str] = {}
                for w in weapons:
                    wid = w["id"]
                    w_ammo = w.get("ammo")
                    with weapons_col, ui.column().classes("w-full gap-1 py-1.5 border-b border-gray-800") as w_wrap:
                        weapon_el_map[w_wrap.id] = wid
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                if len(weapons) > 1:
                                    render_drag_handle()
                                ui.label(w["name"]).classes("text-sm font-semibold text-white")
                                ui.badge(f"DV {w['dv_computed']}", color="red-9").classes("font-mono text-xs")
                                dv_formula = w.get("dv_formula") or w["dv_raw"]
                                if dv_formula and dv_formula != w["dv_computed"]:
                                    ui.label(f"({dv_formula})").classes("text-[11px] text-gray-400")
                                ui.badge(w["weapon_type"], color="grey-9").classes("text-[10px]")
                                if w.get("container_id") and w["container_id"] in containers_by_id:
                                    render_container_badge(containers_by_id[w["container_id"]])
                            with ui.row().classes("items-center gap-0.5 no-wrap"):
                                if w_ammo and w_ammo.get("mode") in ("magazine", "reserve"):
                                    render_ammo_inline(
                                        w_ammo,
                                        reserve_by_id,
                                        on_delta=lambda delta, item_id=wid: _ammo_delta(item_id, delta),
                                        on_reload=lambda item_id=wid: _ammo_reload(item_id),
                                    )
                                elif w_ammo and w_ammo.get("mode") == "quantity":
                                    qty_val = int(w.get("quantity", 1))
                                    q_cls = "text-red-400 font-bold" if qty_val <= 0 else "text-cyan-300 font-semibold"
                                    with ui.row().classes("items-center gap-0.5 no-wrap"):
                                        ui.label(f"Qty: {qty_val}").classes(f"text-xs {q_cls}")
                                        render_pm_adjuster(
                                            lambda delta, item_id=wid: _ammo_delta(item_id, delta),
                                            minus_tooltip="Use / throw 1",
                                            plus_tooltip="Recover / add 1",
                                        )
                                if containers:
                                    render_container_move_button(
                                        w.get("container_id"),
                                        containers,
                                        on_move=lambda cid, item_id=wid: _move_weapon_container(item_id, cid),
                                    )
                                ui.button(
                                    icon="edit",
                                    on_click=lambda item_id=wid: _open_weapon_dialog(item_id),
                                ).props("flat round dense size=xs color=primary")
                                ui.button(
                                    icon="delete",
                                    on_click=lambda item_id=wid: _delete_weapon(item_id),
                                ).props("flat round dense size=xs").classes("text-red-400")
                        with ui.row().classes("items-center gap-1 flex-wrap"):
                            for r_lbl, r_val in w["ranges"]:
                                ui.badge(f"{r_lbl}: {r_val}", color=_range_badge_color(r_val)).classes("font-mono text-[10px]")
                        if w.get("notes"):
                            ui.label(w["notes"]).classes("text-xs text-gray-400")
                wire_sortable_list(weapons_col, weapon_el_map, _reorder_weapons)

            # Spells
            ui.separator().classes("my-3")
            with ui.row().classes("w-full items-center justify-between mb-1"):
                ui.label("SPELLS").classes("text-xs font-bold tracking-wider text-purple-300")
                with ui.row().classes("items-center gap-1"):
                    if sustained_count > 0:
                        ui.badge(f"Sustaining: {sustained_count}", color="purple-8").classes("text-[11px]")
                    if len(spells) > 1:
                        render_sort_menu(
                            [
                                ("Name (A–Z)", lambda: _sort_spells(lambda d: (d.get("name") or "").lower())),
                                ("Sustained first", lambda: _sort_spells(lambda d: (0 if d.get("sustained_active") else 1, (d.get("name") or "").lower()))),
                            ],
                            tooltip="Sort spells",
                        )

            if not spells:
                ui.label("No spells learned (Awakened Sorcery runners add spells here).").classes("text-xs text-gray-500 italic")
            else:
                spells_col = ui.column().classes("w-full gap-0")
                spell_el_map: dict[int, str] = {}
                for sp in spells:
                    sid = sp["id"]
                    with spells_col, ui.column().classes("w-full gap-0.5 py-1.5 border-b border-gray-800") as sp_wrap:
                        spell_el_map[sp_wrap.id] = sid
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                if len(spells) > 1:
                                    render_drag_handle()
                                ui.label(sp["name"]).classes("text-sm font-semibold text-white")
                                ui.badge(sp["category"], color="purple-9").classes("text-[10px]")
                                ui.badge("Sustained" if sp["duration"] == "S" else "Instant", color="indigo-9").classes("text-[10px]")
                                if sp.get("threshold"):
                                    ui.label(f"Thr: {sp['threshold']}").classes("text-xs text-gray-300")
                            with ui.row().classes("items-center gap-1"):
                                if sp["duration"] == "S":
                                    ui.checkbox(
                                        "Active",
                                        value=bool(sp.get("sustained_active", False)),
                                        on_change=lambda e, spell_id=sid: _toggle_sustained(spell_id, bool(e.value)),
                                    ).props("dense color=purple").classes("text-xs")
                                ui.button(
                                    icon="delete",
                                    on_click=lambda spell_id=sid: _delete_spell(spell_id),
                                ).props("flat round dense size=xs").classes("text-red-400")
                        if sp.get("notes"):
                            ui.label(sp["notes"]).classes("text-xs text-gray-400")
                wire_sortable_list(spells_col, spell_el_map, _reorder_spells)

    _section()
    return _section
