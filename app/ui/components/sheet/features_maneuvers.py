"""Combat maneuvers sub-tab — used by the dispatcher in `features.py`.

Renders the Advanced 5e combat-maneuvers panel: tradition badges,
exertion tracker, and the per-maneuver list with add/edit dialogs.
The maneuver-system header (DC, attack bonus, exertion max, known
traditions) has its own edit dialog inside this module.

Each maneuver row toggles an extended view (label:value block + markdown
description, PHB-independent) on a whole-row click, matching the spell
list; the trailing edit/delete buttons sit outside the clickable area.
"""

from nicegui import ui

from app.schemas.char_sheet_specific import CharacterCombatManeuver
from app.rule_systems import SheetStyle, compatible_catalog_styles, short_label_for_style
from app.services.global_items_service import list_combat_maneuvers
from app.services.reorder_helpers import (
    MANEUVER_SORT_OPTIONS,
    reorder_by_ordered_ids,
    sort_maneuvers_for_display,
)
from app.services.session import service_session
from app.ui.components.sheet.helpers import (
    render_detail_pairs,
    render_plain_markdown,
    toggle_element_display,
)
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    wire_sortable_list,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


def _render_maneuvers_tab(state, cs, maneuvers_data, maneuvers, _save, user=None):
    with ui.row().classes('w-full gap-4 items-center flex-wrap mb-1'):
        ui.label(f"Traditions: {maneuvers_data['known_traditions'] or '—'}").classes('text-gray-300 text-sm')
    with ui.row().classes('w-full gap-4 items-center flex-wrap mb-2'):
        ui.badge(f"DC {maneuvers_data['maneuver_dc']}", color='indigo').props('dense')
        ui.badge(f"Attack +{maneuvers_data['maneuver_attack']}", color='teal').props('dense')
        ui.label(f"Exertion: {maneuvers_data['exertion_current']} / {maneuvers_data['exertion_max']}").classes('text-white text-sm font-bold')

        async def _exertion_adjust(delta: int):
            cur = state["cs"]
            new_val = max(0, min(cur.exertion_max, cur.exertion_current + delta))
            await _save({"exertion_current": new_val})

        ui.button(icon='remove', on_click=lambda: _exertion_adjust(-1)).props('flat round dense size=sm')
        ui.button(icon='add', on_click=lambda: _exertion_adjust(1)).props('flat round dense size=sm')
        ui.label(f"Known: {maneuvers_data['maneuvers_known']}").classes('text-gray-400 text-xs')
        ui.label(f"Max Degree: {maneuvers_data['max_degree']}").classes('text-gray-400 text-xs')

    def _open_edit_maneuver_header():
        with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
            ui.label("Edit Combat Maneuver Settings").classes('text-lg font-bold mb-2 text-white')
            inp_traditions = ui.input("Known Traditions (comma-separated)", value=cs.known_traditions).classes('w-full').props('dense')
            with ui.row().classes('w-full gap-2'):
                inp_ex_cur = ui.number("Exertion Current", value=cs.exertion_current, step=1).classes('flex-1').props('dense')
                inp_ex_max = ui.number("Exertion Max", value=cs.exertion_max, step=1).classes('flex-1').props('dense')
            with ui.row().classes('w-full gap-2'):
                inp_known = ui.number("Maneuvers Known", value=cs.maneuvers_known, step=1, min=0).classes('flex-1').props('dense')
                inp_deg   = ui.number("Max Degree", value=cs.max_degree, step=1, min=0).classes('flex-1').props('dense')
            with ui.row().classes('w-full gap-2'):
                inp_atk_misc = ui.number("Attack Misc", value=cs.maneuver_attack_misc, step=1).classes('flex-1').props('dense')
                inp_dc_misc  = ui.number("DC Misc", value=cs.maneuver_dc_misc, step=1).classes('flex-1').props('dense')
            with ui.row().classes('w-full justify-end gap-2 mt-4'):
                ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')
                async def _save_header():
                    await _save({
                        "known_traditions": (inp_traditions.value or "").strip(),
                        "exertion_current": int(inp_ex_cur.value or 0),
                        "exertion_max": int(inp_ex_max.value or 0),
                        "maneuvers_known": int(inp_known.value or 0),
                        "max_degree": int(inp_deg.value or 0),
                        "maneuver_attack_misc": int(inp_atk_misc.value or 0),
                        "maneuver_dc_misc": int(inp_dc_misc.value or 0),
                    })
                    dialog.close()
                ui.button("Save", on_click=_save_header).props('unelevated color=primary')
        dialog.open()

    sort_mode = getattr(state["cs"], "maneuver_sort", "degree") or "degree"
    if sort_mode not in MANEUVER_SORT_OPTIONS:
        sort_mode = "degree"
    is_custom_sort = sort_mode == "custom"

    async def _on_sort_change(e):
        new_mode = e.value or "degree"
        if new_mode == getattr(state["cs"], "maneuver_sort", "degree"):
            return
        await _save({"maneuver_sort": new_mode})

    async def _reorder_maneuvers(new_ids: list[str]):
        cur_dicts = [cm.model_dump() for cm in state["cs"].combat_maneuvers]
        await _save({"combat_maneuvers": reorder_by_ordered_ids(cur_dicts, new_ids)})

    async def _reset_maneuver_order():
        cur_dicts = [cm.model_dump() for cm in state["cs"].combat_maneuvers]
        cur_dicts.sort(key=lambda m: (int(m.get("degree") or 0), (m.get("name") or "").lower()))
        await _save({"combat_maneuvers": cur_dicts})

    with ui.row().classes('w-full items-center justify-between flex-wrap gap-2 mb-2'):
        ui.button(icon='edit', on_click=_open_edit_maneuver_header).props('flat round dense color=primary')
        if len(maneuvers) > 1:
            with ui.row().classes('items-center gap-1'):
                ui.label("Sort:").classes('text-xs text-gray-500')
                ui.select(
                    MANEUVER_SORT_OPTIONS,
                    value=sort_mode,
                    on_change=_on_sort_change,
                ).props('dense outlined dark options-dense').classes('w-36 text-xs')
                if is_custom_sort:
                    ui.button(
                        "Reset",
                        icon='restart_alt',
                        on_click=_reset_maneuver_order,
                        color=None,
                    ).props('flat dense no-caps').classes('text-slate-400 text-xs').tooltip(
                        "Reset stored order to Degree → Name"
                    )

    if not maneuvers:
        ui.label("No combat maneuvers added yet.").classes('text-gray-500 italic text-sm py-2')
    else:
        sorted_maneuvers = sort_maneuvers_for_display(maneuvers, sort_mode)
        maneuvers_col = ui.column().classes('w-full gap-0')
        maneuver_el_map: dict[int, str] = {}
        for m in sorted_maneuvers:
            mid = m['id']
            mname = m['name']
            with maneuvers_col, ui.column().classes('w-full gap-0') as m_wrap:
                maneuver_el_map[m_wrap.id] = mid
                with ui.row().classes('w-full items-center border-b border-gray-800 py-1 gap-2'):
                    if is_custom_sort and len(sorted_maneuvers) > 1:
                        render_drag_handle()
                    # Whole info area toggles the extended view; the edit/delete
                    # buttons sit outside it so their clicks never reach the toggle.
                    info_row = ui.row().classes('flex-1 items-center gap-2 cursor-pointer no-wrap')
                    with info_row:
                        ui.label(str(m['degree'])).classes('w-6 text-center text-xs text-gray-400')
                        ui.label(mname).classes('text-white text-sm flex-1')
                        ui.label(m.get('tradition') or '—').classes('w-20 text-gray-400 text-xs')
                        ui.label(str(m.get('exertion_cost', 0))).classes('w-8 text-center text-gray-400 text-xs')
                        ui.label(m.get('action_type') or '—').classes('w-8 text-center text-gray-400 text-xs')
                        if m.get('stance'):
                            ui.icon('shield', size='xs').classes('text-amber-400')
                        else:
                            ui.label('').classes('w-4')
                    ui.button(icon='edit', on_click=lambda target_id=mid: _open_edit_maneuver(state, _save, target_id)).props('flat round dense color=primary')
                    async def _rm_maneuver(target_id=mid):
                        updated = [cm.model_dump() for cm in state["cs"].combat_maneuvers if cm.id != target_id]
                        await _save({"combat_maneuvers": updated})
                    ui.button(icon='delete', on_click=_rm_maneuver).props('flat round dense color=negative')
                desc_row = ui.column().classes('w-full pl-8 py-1 gap-1 border-b border-gray-800').set_visibility(False)
                with desc_row:
                    render_detail_pairs([
                        ("Degree", str(m['degree'])),
                        ("Tradition", m.get('tradition')),
                        ("Exertion Cost", str(m.get('exertion_cost', 0))),
                        ("Action Type", m.get('action_type')),
                        ("Stance", "Yes" if m.get('stance') else "No"),
                    ])
                    render_plain_markdown(m.get('description'))
                info_row.on('click', lambda dr=desc_row: toggle_element_display(dr))
        if is_custom_sort:
            wire_sortable_list(maneuvers_col, maneuver_el_map, _reorder_maneuvers)

    tradition_options = [t.strip() for t in cs.known_traditions.split(',') if t.strip()] if cs.known_traditions else []

    ui.button("Add Combat Maneuver", icon='add', on_click=lambda: _open_add_maneuver(state, _save, tradition_options, user=user)).props('unelevated color=indigo').classes('mt-2')


async def _open_add_maneuver(state, _save, tradition_options, user=None):
    cur_style = state["cs"].style
    compat_styles = compatible_catalog_styles(cur_style, "combat_maneuvers")
    owner_id = user.id if user else None
    async with service_session() as session:
        lib_rows = list(await list_combat_maneuvers(session, [cur_style], owner_id=owner_id))

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-lg').style(DIALOG_CARD_STYLE):
        ui.label("Add Combat Maneuver").classes('text-lg font-bold mb-2 text-white')

        lib_map: dict[str, object] = {}
        loaded_rows: list = list(lib_rows)

        def _maneuver_books(rows) -> dict[str, str]:
            books = sorted({(getattr(r, "reference", None) or "").strip() for r in rows if (getattr(r, "reference", None) or "").strip()})
            opts = {"__all__": f"All Source Books ({len(books)})" if books else "All Source Books"}
            for b in books:
                opts[b] = b
            return opts

        def _build_maneuver_map(rows, want_book: str, multi_sys: bool) -> list[str]:
            lib_map.clear()
            filtered = [
                r for r in rows
                if want_book == "__all__" or (getattr(r, "reference", None) or "").strip() == want_book
            ]
            name_counts: dict[str, int] = {}
            for r in filtered:
                name_counts[r.name] = name_counts.get(r.name, 0) + 1
            distinct_books = {(getattr(r, "reference", None) or "").strip() for r in filtered if (getattr(r, "reference", None) or "").strip()}
            show_ref = multi_sys or len(distinct_books) > 1
            for r in filtered:
                deg = f"Deg {r.tier}" if r.tier else ""
                trad = r.tradition or ""
                ref_tag = (getattr(r, "reference", None) or "").strip()
                parts = [p for p in (deg, trad) if p]
                if (show_ref or name_counts.get(r.name, 0) > 1) and ref_tag:
                    parts.append(ref_tag)
                elif multi_sys and getattr(r, "source", None):
                    parts.append(short_label_for_style(r.source))
                tag = " · ".join(parts)
                lbl = f"{r.name} ({tag})" if tag else r.name
                if lbl in lib_map:
                    n = 2
                    while f"{lbl} [{n}]" in lib_map:
                        n += 1
                    lbl = f"{lbl} [{n}]"
                lib_map[lbl] = r
            return ["Custom…"] + list(lib_map.keys())

        systems_sel = None
        book_sel = None
        lib_select = None
        if lib_rows or len(compat_styles) > 1:
            with ui.row().classes("w-full gap-2 items-center mb-1 flex-wrap"):
                if len(compat_styles) > 1:
                    systems_sel = ui.select(
                        options={s.value: short_label_for_style(s) for s in compat_styles},
                        value=[cur_style.value],
                        multiple=True,
                        label="Rule Systems",
                    ).props("dense outlined dark options-dense use-chips").classes("flex-1 min-w-[180px]")
                book_sel = ui.select(
                    options=_maneuver_books(loaded_rows),
                    value="__all__",
                    label="Source Book",
                ).props("dense outlined dark options-dense").classes("flex-1 min-w-[160px]")

            init_opts = _build_maneuver_map(loaded_rows, "__all__", False)
            lib_select = ui.select(
                options=init_opts,
                value="Custom…",
                with_input=True,
                label="Pick from Library (optional)",
            ).props('dense outlined dark').classes('w-full mb-2')

            def _refresh_maneuver_options(_=None):
                want_book = book_sel.value if book_sel is not None else "__all__"
                multi_sys = systems_sel is not None and len(systems_sel.value or []) > 1
                opts = _build_maneuver_map(loaded_rows, want_book, multi_sys)
                lib_select.options = opts
                if lib_select.value not in opts:
                    lib_select.value = "Custom…"
                lib_select.update()

            if book_sel is not None:
                book_sel.on_value_change(_refresh_maneuver_options)

            if systems_sel is not None:
                async def _on_man_sys_change(_=None):
                    vals = list(systems_sel.value or [])
                    chosen = [SheetStyle(v) for v in vals if v in {s.value for s in compat_styles}] or [cur_style]
                    async with service_session() as session:
                        loaded_rows[:] = list(await list_combat_maneuvers(session, chosen, owner_id=owner_id))
                    if book_sel is not None:
                        bopts = _maneuver_books(loaded_rows)
                        book_sel.options = bopts
                        if book_sel.value not in bopts:
                            book_sel.value = "__all__"
                        book_sel.update()
                    _refresh_maneuver_options()

                systems_sel.on_value_change(_on_man_sys_change)

        inp_name    = ui.input("Name").classes('w-full')
        inp_degree  = ui.number("Degree", value=1, min=1, max=5, step=1).classes('w-full').props('dense')
        inp_trad    = ui.select(tradition_options + ["Other..."], label="Tradition", value=tradition_options[0] if tradition_options else None).classes('w-full')
        inp_trad_custom = ui.input("Custom Tradition").classes('w-full').props('dense').bind_visibility_from(inp_trad, 'value', value='Other...')
        with ui.row().classes('w-full gap-2'):
            inp_cost   = ui.number("Exertion Cost", value=0, min=0, step=1).classes('flex-1').props('dense')
            inp_action = ui.select(["A", "BA", "R"], label="Action Type", value="A").classes('flex-1').props('dense')
        inp_stance  = ui.checkbox("Stance")
        inp_desc    = ui.textarea("Description").classes('w-full').props('rows=3')

        if lib_select is not None:
            def _on_lib_pick(_=None):
                row = lib_map.get(lib_select.value)
                if row is None:
                    return
                inp_name.set_value(row.name)
                try:
                    inp_degree.set_value(int(str(row.tier or "1").strip()))
                except ValueError:
                    inp_degree.set_value(1)
                trad = (row.tradition or "").strip()
                if trad in tradition_options:
                    inp_trad.set_value(trad)
                    inp_trad_custom.set_value("")
                elif trad:
                    inp_trad.set_value("Other...")
                    inp_trad_custom.set_value(trad)
                try:
                    inp_cost.set_value(int(str(row.exertion or "1").strip()))
                except ValueError:
                    inp_cost.set_value(1)
                act_raw = (row.activation or "A").strip()
                act_base = act_raw.split("(")[0].strip().upper()
                inp_action.set_value(act_base if act_base in {"A", "BA", "R"} else "A")
                inp_stance.set_value("stance" in act_raw.lower())
                inp_desc.set_value(row.description or "")

            lib_select.on_value_change(_on_lib_pick)
        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')
            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                trad = inp_trad_custom.value.strip() if inp_trad.value == "Other..." else (inp_trad.value or "")
                entry = CharacterCombatManeuver(
                    name=name,
                    degree=int(inp_degree.value or 1),
                    tradition=trad,
                    exertion_cost=int(inp_cost.value or 0),
                    action_type=inp_action.value or "",
                    stance=bool(inp_stance.value),
                    description=(inp_desc.value or "").strip(),
                )
                updated = [cm.model_dump() for cm in state["cs"].combat_maneuvers] + [entry.model_dump()]
                await _save({"combat_maneuvers": updated})
                dialog.close()
            ui.button("Add", on_click=_confirm).props('unelevated color=primary')
    dialog.open()


def _open_edit_maneuver(state, _save, maneuver_id):
    cs_init = state["cs"]
    man_obj = next((cm for cm in cs_init.combat_maneuvers if cm.id == maneuver_id), None)
    if not man_obj:
        return
    target_id = man_obj.id
    tradition_options = [t.strip() for t in cs_init.known_traditions.split(',') if t.strip()] if cs_init.known_traditions else []
    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
        ui.label("Edit Combat Maneuver").classes('text-lg font-bold mb-2 text-white')
        inp_name    = ui.input("Name", value=man_obj.name).classes('w-full')
        inp_degree  = ui.number("Degree", value=man_obj.degree, min=1, max=5, step=1).classes('w-full').props('dense')
        cur_trad = man_obj.tradition or ""
        trad_val = cur_trad if cur_trad in tradition_options else ("Other..." if cur_trad else (tradition_options[0] if tradition_options else None))
        inp_trad    = ui.select(tradition_options + ["Other..."], label="Tradition", value=trad_val).classes('w-full')
        inp_trad_custom = ui.input("Custom Tradition", value=cur_trad if trad_val == "Other..." else "").classes('w-full').props('dense').bind_visibility_from(inp_trad, 'value', value='Other...')
        with ui.row().classes('w-full gap-2'):
            inp_cost   = ui.number("Exertion Cost", value=man_obj.exertion_cost, min=0, step=1).classes('flex-1').props('dense')
            inp_action = ui.select(["A", "BA", "R"], label="Action Type", value=man_obj.action_type or "A").classes('flex-1').props('dense')
        inp_stance  = ui.checkbox("Stance", value=man_obj.stance)
        inp_desc    = ui.textarea("Description", value=man_obj.description or "").classes('w-full').props('rows=3')
        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')
            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                trad = inp_trad_custom.value.strip() if inp_trad.value == "Other..." else (inp_trad.value or "")
                entry = CharacterCombatManeuver(
                    id=target_id,
                    name=name,
                    degree=int(inp_degree.value or 1),
                    tradition=trad,
                    exertion_cost=int(inp_cost.value or 0),
                    action_type=inp_action.value or "",
                    stance=bool(inp_stance.value),
                    description=(inp_desc.value or "").strip(),
                )
                updated = [
                    entry.model_dump() if cm.id == target_id else cm.model_dump()
                    for cm in state["cs"].combat_maneuvers
                ]
                await _save({"combat_maneuvers": updated})
                dialog.close()
            ui.button("Save", on_click=_confirm).props('unelevated color=primary')
    dialog.open()
