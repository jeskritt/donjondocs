"""
AI Helper Docstring
Purpose: Shadowrun: Anarchy 2.0 Roleplay Traits (5 Keywords, 4 Dispositions, 4 Cues), Equipment & Nuyen list, and inline Risk & Glitch Reference Table card.
Interactions:
- `app.services.global_items_service.list_items`: populates standard runner equipment picker.
- `app.builders.shadowrun_anarchy`: provides `keywords`, `dispositions`, `cues`, `equipment`, `risk_table`, `glitch_scale`.
"""

from __future__ import annotations

import uuid

from nicegui import ui

from app.rule_systems import SheetStyle
from app.schemas.char_sheet_global import InventoryContainer
from app.services.global_items_service import list_items
from app.services.inventory_helpers import (
    looks_like_container_item,
    parse_ammo_bundle,
    remove_container_and_unassign,
    summarize_container_stats,
)
from app.services.session import service_session
from app.ui.components.sheet.helpers import render_pm_adjuster
from app.ui.components.sheet.inventory_ui import (
    open_container_dialog,
    render_container_move_button,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


def _render_anarchy_identity_gear(state, char_id, user, _save):
    """Render Keywords, Dispositions, Cues, Equipment & Risk Reference card."""

    def _open_traits_dialog():
        cs = state["cs"]
        kws = list(cs.keywords) + [""] * max(0, 5 - len(cs.keywords))
        disps = list(cs.dispositions) + [""] * max(0, 4 - len(cs.dispositions))
        cues = list(cs.cues) + [""] * max(0, 4 - len(cs.cues))

        with ui.dialog() as dlg, ui.card().classes("w-full max-w-2xl").style(DIALOG_CARD_STYLE):
            ui.label("Edit Keywords, Dispositions & Cues").classes("text-lg font-bold text-white mb-2")

            ui.label("Keywords (5)").classes("text-xs font-bold text-cyan-400")
            kw_inputs = [ui.input(f"Keyword {i + 1}", value=kws[i]).props("dense outlined dark").classes("w-full") for i in range(5)]

            ui.label("Dispositions (4 — spend Edge for Advantage, act against self for +1 Edge)").classes("text-xs font-bold text-amber-300 mt-3")
            disp_inputs = [ui.input(f"Disposition {i + 1}", value=disps[i]).props("dense outlined dark").classes("w-full") for i in range(4)]

            ui.label("Cues (4 — signature quotes)").classes("text-xs font-bold text-purple-300 mt-3")
            cue_inputs = [ui.input(f"Cue {i + 1}", value=cues[i]).props("dense outlined dark").classes("w-full") for i in range(4)]

            bio_in = ui.textarea("Background / Bio", value=cs.bio or "").props("dense outlined dark autogrow").classes("w-full mt-3")

            async def _commit():
                await _save({
                    "keywords": [(x.value or "").strip() for x in kw_inputs],
                    "dispositions": [(x.value or "").strip() for x in disp_inputs],
                    "cues": [(x.value or "").strip() for x in cue_inputs],
                    "bio": (bio_in.value or "").strip(),
                })
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close).props("flat").style("color:#94A3B8;")
                ui.button("Save", on_click=_commit).props("unelevated color=primary")
        dlg.open()

    async def _delete_gear(gear_id: str):
        items = [g.model_dump() for g in state["cs"].equipment if g.id != gear_id]
        await _save({"equipment": items})

    async def _adjust_gear_qty(gear_id: str, delta: int):
        items = [g.model_dump() for g in state["cs"].equipment]
        for g in items:
            if g.get("id") == gear_id:
                g["quantity"] = max(0, int(g.get("quantity", 1)) + delta)
                break
        await _save({"equipment": items})

    async def _move_gear_container(gear_id: str, container_id: str | None):
        items = [g.model_dump() for g in state["cs"].equipment]
        for g in items:
            if g.get("id") == gear_id:
                g["container_id"] = container_id
                break
        if container_id:
            state.setdefault("containers_open", {})[container_id] = True
        await _save({"equipment": items})

    async def _save_containers(new_containers: list[dict]):
        open_map = state.setdefault("containers_open", {})
        for c in new_containers:
            open_map.setdefault(c["id"], True)
        await _save({"inventory_containers": new_containers})

    async def _toggle_container_carried(cid: str):
        updated = []
        for c in state["cs"].inventory_containers:
            d = c.model_dump()
            if c.id == cid:
                d["carried"] = not bool(d.get("carried", True))
            updated.append(d)
        await _save({"inventory_containers": updated})

    async def _delete_container(cid: str):
        cs = state["cs"]
        new_c, [new_eq, new_w, new_a] = remove_container_and_unassign(
            [c.model_dump() for c in cs.inventory_containers],
            [
                [g.model_dump() for g in cs.equipment],
                [w.model_dump() for w in cs.weapons],
                [a.model_dump() for a in cs.armor],
            ],
            cid,
        )
        state.setdefault("containers_open", {}).pop(cid, None)
        await _save({
            "inventory_containers": new_c,
            "equipment": new_eq,
            "weapons": new_w,
            "armor": new_a,
        })

    async def _open_gear_dialog(edit_id: str | None = None):
        cs = state["cs"]
        existing = next((g for g in cs.equipment if g.id == edit_id), None) if edit_id else None
        is_edit = existing is not None
        lib_rows = []
        if not is_edit:
            async with service_session() as session:
                lib_rows = await list_items(session, SheetStyle.SHADOWRUN_ANARCHY_2, owner_id=user.id)

        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
            ui.label("Edit Equipment" if is_edit else "Add Equipment").classes("text-lg font-bold text-white mb-2")
            lib_map = {r.name: r for r in lib_rows}
            lib_select = None
            if not is_edit:
                lib_select = ui.select(
                    options=["Custom…"] + list(lib_map.keys()),
                    value="Custom…",
                    with_input=True,
                    label="Pick from Library (optional)",
                ).props("dense outlined dark").classes("w-full")

            name_in = ui.input("Item Name*", value=existing.name if is_edit else "").props("dense outlined dark").classes("w-full mt-2")
            with ui.row().classes("w-full gap-2 mt-2"):
                cat_in = ui.input("Category", value=existing.category if is_edit else "Gear").props("dense outlined dark").classes("flex-1")
                cost_in = ui.number("Cost (¥)", value=existing.cost if is_edit else 2500, min=0, step=500).props("dense outlined dark").classes("flex-1")
                qty_in = ui.number("Qty", value=existing.quantity if is_edit else 1, min=0, step=1).props("dense outlined dark").classes("w-20")
            notes_in = ui.input("Notes / Effect", value=existing.notes if is_edit else "").props("dense outlined dark").classes("w-full mt-2")

            containers = list(cs.inventory_containers or [])
            container_sel = None
            if containers:
                c_opts = {"": "Ungrouped / Loose"}
                for c in containers:
                    c_opts[c.id] = c.name + (" (Stored)" if (c.kind == "container" and not c.carried) else "")
                init_cid = (existing.container_id if is_edit and existing.container_id in c_opts else "")
                container_sel = ui.select(options=c_opts, value=init_cid, label="Group / Container").props("dense outlined dark").classes("w-full mt-2")

            seed_container_box = None
            merge_stack_box = None
            if not is_edit:
                merge_stack_box = ui.checkbox("Add to existing stack", value=True).classes("mt-1 text-xs text-cyan-300")
                merge_stack_box.set_visibility(False)
                seed_container_box = ui.checkbox("Also create container group", value=False).classes("mt-1 text-xs text-emerald-300")
                seed_container_box.set_visibility(False)

                def _find_existing_gear(nm: str):
                    low = (nm or "").strip().lower()
                    if not low:
                        return None
                    return next(
                        (g for g in cs.equipment if (g.name or "").strip().lower() == low),
                        None,
                    )

                def _refresh_gear_merge(_=None):
                    match = _find_existing_gear(name_in.value or "")
                    if match is None:
                        merge_stack_box.set_visibility(False)
                        return
                    add_q = max(1, int(qty_in.value or 1))
                    merge_stack_box.set_text(
                        f"Add to existing '{match.name}' stack ({match.quantity} → {match.quantity + add_q})"
                    )
                    merge_stack_box.set_visibility(True)

                name_in.on_value_change(_refresh_gear_merge)
                qty_in.on_value_change(_refresh_gear_merge)

            if lib_select is not None:
                def _apply_gear(_=None):
                    row = lib_map.get(lib_select.value)
                    if row is None:
                        if seed_container_box is not None:
                            seed_container_box.set_value(False)
                            seed_container_box.set_visibility(False)
                        return
                    pack_size, unpacked_name, default_unpack = parse_ammo_bundle(
                        row.name, getattr(row, "type", None), getattr(row, "effects", None)
                    )
                    if pack_size is not None and default_unpack:
                        name_in.set_value(unpacked_name)
                        qty_in.set_value(pack_size)
                    else:
                        name_in.set_value(row.name)
                        qty_in.set_value(1)
                    cat_in.set_value(row.type or "Gear")
                    raw_cost = (row.value or "2500").replace(",", "").replace("¥", "").strip()
                    try:
                        cost_in.set_value(int(raw_cost))
                    except ValueError:
                        cost_in.set_value(2500)
                    notes_in.set_value(row.effects or row.description or "")
                    if seed_container_box is not None:
                        is_cont = looks_like_container_item(row.name, bool(getattr(row, "is_container", False)))
                        seed_container_box.set_value(False)
                        seed_container_box.set_visibility(is_cont)
                    if merge_stack_box is not None:
                        merge_stack_box.set_value(True)
                        _refresh_gear_merge()

                lib_select.on_value_change(_apply_gear)

            async def _commit():
                nm = (name_in.value or "").strip()
                if not nm:
                    notify_error("Item name is required.")
                    return
                chosen_cid = (
                    ((container_sel.value or "").strip() or None)
                    if container_sel is not None
                    else (existing.container_id if is_edit else None)
                )
                add_qty = max(0, int(qty_in.value or 0))
                items = [g.model_dump() for g in state["cs"].equipment]
                merged = False
                if (
                    not is_edit
                    and merge_stack_box is not None
                    and merge_stack_box.visible
                    and merge_stack_box.value
                ):
                    low_nm = nm.lower()
                    for g in items:
                        if (g.get("name") or "").strip().lower() == low_nm:
                            g["quantity"] = max(0, int(g.get("quantity", 1)) + max(1, add_qty))
                            merged = True
                            break
                if not merged:
                    payload = {
                        "id": existing.id if is_edit else str(uuid.uuid4()),
                        "name": nm,
                        "category": (cat_in.value or "Gear").strip(),
                        "cost": int(cost_in.value or 0),
                        "quantity": add_qty,
                        "container_id": chosen_cid,
                        "notes": (notes_in.value or "").strip(),
                        "is_custom": True if is_edit else (lib_select.value == "Custom…"),
                    }
                    if is_edit:
                        items = [payload if g.get("id") == existing.id else g for g in items]
                    else:
                        items.append(payload)
                updates: dict = {"equipment": items}
                if (
                    not is_edit
                    and seed_container_box is not None
                    and seed_container_box.visible
                    and seed_container_box.value
                ):
                    new_c = InventoryContainer(name=nm)
                    state.setdefault("containers_open", {})[new_c.id] = True
                    updates["inventory_containers"] = [
                        c.model_dump() for c in (state["cs"].inventory_containers or [])
                    ] + [new_c.model_dump()]
                await _save(updates)
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close).props("flat").style("color:#94A3B8;")
                ui.button("Save" if is_edit else "Add", on_click=_commit).props("unelevated color=primary")
        dlg.open()

    async def _open_add_gear():
        await _open_gear_dialog(None)

    @ui.refreshable
    def _section():
        vd = state["vd"]
        kws = [k for k in vd.get("keywords", []) if k]
        disps = [d for d in vd.get("dispositions", []) if d]
        cues = [c for c in vd.get("cues", []) if c]
        gear = vd.get("equipment", [])
        bio = vd.get("bio", "")

        with ui.card().classes("flex-1 min-w-[320px]"):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label("Keywords, Dispositions & Cues").classes("text-lg font-bold text-white")
                ui.button("Edit", icon="edit", on_click=_open_traits_dialog).props("flat dense").classes("text-cyan-300 text-xs")

            ui.label("KEYWORDS").classes("text-xs font-bold tracking-wider text-cyan-400")
            if kws:
                with ui.row().classes("w-full gap-1.5 flex-wrap my-1"):
                    for k in kws:
                        ui.badge(k, color="cyan-9").classes("text-xs py-1 px-2")
            else:
                ui.label("Click Edit to add 5 Keywords.").classes("text-xs text-gray-500 italic my-1")

            ui.label("DISPOSITIONS").classes("text-xs font-bold tracking-wider text-amber-300 mt-2")
            if disps:
                with ui.row().classes("w-full gap-1.5 flex-wrap my-1"):
                    for d in disps:
                        ui.badge(d, color="amber-9").classes("text-xs py-1 px-2")
            else:
                ui.label("No Dispositions yet.").classes("text-xs text-gray-500 italic my-1")

            ui.label("CUES").classes("text-xs font-bold tracking-wider text-purple-300 mt-2")
            if cues:
                with ui.column().classes("w-full gap-1 my-1"):
                    for c in cues:
                        ui.label(f"“{c}”").classes("text-xs italic text-gray-200 pl-2 border-l-2 border-purple-700")
            else:
                ui.label("No Cues yet.").classes("text-xs text-gray-500 italic my-1")

            if bio:
                ui.separator().classes("my-2")
                ui.label(bio).classes("text-xs text-gray-300 whitespace-pre-wrap")

            ui.separator().classes("my-3")
            containers = vd.get("inventory_containers", [])
            containers_open: dict[str, bool] = state.setdefault("containers_open", {})
            weapons = vd.get("weapons", [])
            armors = vd.get("armor", [])

            with ui.row().classes("w-full items-center justify-between mb-1 gap-1 flex-wrap"):
                ui.label("Equipment").classes("text-sm font-semibold text-gray-200")
                with ui.row().classes("items-center gap-1"):
                    ui.button(
                        "New Group",
                        icon="create_new_folder",
                        on_click=lambda: open_container_dialog(containers, _save_containers),
                    ).props("flat dense").classes("text-emerald-300 text-xs")
                    ui.button("Add Gear", icon="add", on_click=_open_add_gear).props("flat dense").classes("text-cyan-300 text-xs")

            def _render_gear_rows(rows):
                if not rows:
                    ui.label("Empty.").classes("text-xs text-gray-500 italic py-1 pl-2")
                    return
                for g in rows:
                    gid = g["id"]
                    qty_val = int(g.get("quantity", 1))
                    with ui.row().classes("w-full items-center justify-between py-1 border-b border-gray-800 gap-2"):
                        with ui.column().classes("gap-0 flex-1"):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.label(g["name"]).classes("text-sm text-white font-medium")
                                ui.badge(g["category"], color="grey-9").classes("text-[10px]")
                            if g.get("notes"):
                                ui.label(g["notes"]).classes("text-xs text-gray-400")
                        with ui.row().classes("items-center gap-0.5 no-wrap"):
                            ui.label(f"×{qty_val}").classes(
                                ("text-red-400 font-bold" if qty_val <= 0 else "text-gray-200") + " text-xs font-mono mr-0.5"
                            )
                            render_pm_adjuster(lambda delta, item_id=gid: _adjust_gear_qty(item_id, delta))
                            if containers:
                                render_container_move_button(
                                    g.get("container_id"),
                                    containers,
                                    on_move=lambda cid, item_id=gid: _move_gear_container(item_id, cid),
                                )
                            ui.button(
                                icon="edit",
                                on_click=lambda item_id=gid: _open_gear_dialog(item_id),
                            ).props("flat round dense size=xs color=primary")
                            ui.button(
                                icon="delete",
                                on_click=lambda item_id=gid: _delete_gear(item_id),
                            ).props("flat round dense size=xs").classes("text-red-400")

            if not containers:
                if not gear:
                    ui.label("No equipment listed.").classes("text-xs text-gray-500 italic")
                else:
                    _render_gear_rows(gear)
            else:
                valid_cids = {c["id"] for c in containers}
                for c in containers:
                    cid = c["id"]
                    is_phys = c.get("kind", "container") == "container"
                    carried = bool(c.get("carried", True))
                    is_stored = is_phys and not carried
                    c_gear = [g for g in gear if g.get("container_id") == cid]
                    c_weapons = [w for w in weapons if w.get("container_id") == cid]
                    c_armors = [a for a in armors if a.get("container_id") == cid]
                    stats_txt = summarize_container_stats(c_gear + c_weapons + c_armors)
                    is_open = containers_open.get(cid, True)

                    with ui.expansion(
                        value=is_open,
                        on_value_change=lambda e, target_id=cid: containers_open.__setitem__(target_id, bool(e.value)),
                    ).props('dense header-class="bg-slate-900/70 rounded px-2 py-1"').classes(
                        "w-full mb-1 border border-gray-800 rounded" + (" opacity-75" if is_stored else "")
                    ) as exp:
                        with exp.add_slot("header"):
                            with ui.row().classes("w-full items-center justify-between gap-2 no-wrap"):
                                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                    if is_phys:
                                        ui.icon("backpack" if carried else "inventory_2", size="xs").classes(
                                            "text-cyan-400" if carried else "text-amber-400"
                                        )
                                    else:
                                        ui.icon("folder", size="xs").classes("text-indigo-400")
                                    ui.label(c["name"]).classes("text-xs font-semibold text-white")
                                    ui.label(f"({stats_txt})").classes("text-[11px] text-gray-400")
                                    if is_stored:
                                        ui.badge("Stored", color="amber-9").classes("text-[10px]")
                                with ui.row().classes("items-center gap-0 no-wrap").on("click.stop", lambda: None):
                                    if is_phys:
                                        ui.button(
                                            icon="luggage" if carried else "warehouse",
                                            on_click=lambda target_id=cid: _toggle_container_carried(target_id),
                                        ).props("flat round dense size=xs color=grey").tooltip(
                                            "Carried (click to mark Stored)" if carried else "Stored (click to mark Carried)"
                                        )
                                    ui.button(
                                        icon="edit",
                                        on_click=lambda cont=c: open_container_dialog(containers, _save_containers, editing=cont),
                                    ).props("flat round dense size=xs color=primary").tooltip("Edit group")
                                    ui.button(
                                        icon="delete",
                                        on_click=lambda target_id=cid: _delete_container(target_id),
                                    ).props("flat round dense size=xs color=negative").tooltip("Delete group (gear moves to Ungrouped)")
                        with ui.column().classes("w-full px-2 py-1 gap-1"):
                            if c.get("notes"):
                                ui.label(c["notes"]).classes("text-xs text-gray-400 italic")
                            _render_gear_rows(c_gear)
                            if c_weapons or c_armors:
                                with ui.row().classes("w-full items-center gap-1 flex-wrap pt-1 text-xs text-gray-400"):
                                    ui.label("Also in this group:").classes("text-gray-500")
                                    for sw in c_weapons:
                                        ui.badge(f"{sw['name']} (Weapon)", color="indigo-10").props("outline").classes("text-[10px]")
                                    for sa in c_armors:
                                        ui.badge(f"{sa['name']} (Armor)", color="teal-10").props("outline").classes("text-[10px]")

                loose_gear = [g for g in gear if not g.get("container_id") or g.get("container_id") not in valid_cids]
                if loose_gear or not gear:
                    loose_open = containers_open.get("__loose__", True)
                    loose_stats = summarize_container_stats(loose_gear)
                    with ui.expansion(
                        value=loose_open,
                        on_value_change=lambda e: containers_open.__setitem__("__loose__", bool(e.value)),
                    ).props('dense header-class="bg-slate-900/40 rounded px-2 py-1"').classes(
                        "w-full mb-1 border border-gray-800/70 rounded"
                    ) as lexp:
                        with lexp.add_slot("header"):
                            with ui.row().classes("items-center gap-2"):
                                ui.icon("person", size="xs").classes("text-gray-400")
                                ui.label("Ungrouped / Loose").classes("text-xs font-medium text-gray-300")
                                ui.label(f"({loose_stats})").classes("text-[11px] text-gray-500")
                        with ui.column().classes("w-full px-2 py-1"):
                            if not loose_gear:
                                ui.label("No ungrouped gear.").classes("text-xs text-gray-500 italic py-1")
                            else:
                                _render_gear_rows(loose_gear)

            ui.separator().classes("my-3")
            with ui.expansion("Risk Dice & Glitch Table", icon="casino").props("dense").classes("w-full text-xs text-cyan-300"):
                cols = [
                    {"name": "rr", "label": "RR", "field": "rr", "align": "center"},
                    {"name": "low", "label": "Low", "field": "low", "align": "center"},
                    {"name": "normal", "label": "Normal", "field": "normal", "align": "center"},
                    {"name": "high", "label": "High", "field": "high", "align": "center"},
                    {"name": "extreme", "label": "Extreme", "field": "extreme", "align": "center"},
                ]
                ui.table(columns=cols, rows=vd.get("risk_table", []), row_key="rr").props("dense flat bordered dark hide-bottom").classes("w-full mt-1")
                ui.label(vd.get("glitch_scale", "")).classes("text-[11px] text-gray-400 mt-1")

    _section()
    return _section
