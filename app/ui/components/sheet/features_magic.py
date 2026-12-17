"""Magic & spells sub-tab — used by the dispatcher in `features.py`.

Renders magic resources (slots / per-level / points / Shadowdark /
Ultramodern5 DARK casting / Voidrunner PSIONICS), an optional
extra-resource tracker per resource (e.g. Sorcery Points), and the spell
list with add/edit dialogs. POINTS, DARK, and PSIONICS pools get a +/-
spend control; DARK also shows its Vigor-derived River capacity and Vigor
Regeneration (VR). A PSIONICS resource rewords the card's spell vocabulary
to "Powers" (Power DC, Manifest Atk).

Each spell row toggles an extended view (label:value block + markdown
description, PHB-independent) on a whole-row click; the trailing
edit/delete buttons sit outside the clickable area so they don't toggle.
"""

from nicegui import ui

from app.builders.base import resolve_magic_vocab
from app.schemas.char_sheet_global import MagicType
from app.schemas.char_sheet_specific import (
    CharacterSpell,
    DarkParams,
    ExtraResource,
    MagicResource,
)
from app.rule_systems import (
    SheetStyle,
    compatible_catalog_styles,
    is_a5e_style,
    short_label_for_style,
)
from app.services.global_items_service import (
    extract_spell_classes,
    extract_spell_levels,
    extract_spell_schools,
    filter_spell_catalog_rows,
    format_spell_picker_label,
    list_spells,
    normalize_spell_level,
)
from app.services.reorder_helpers import (
    SPELL_SORT_OPTIONS,
    reorder_by_ordered_ids,
    sort_spells_for_display,
)
from app.services.session import service_session
from app.ui.components.sheet.helpers import (
    _fmt_bonus,
    _render_slot_checkboxes,
    render_detail_pairs,
    render_pm_adjuster,
    render_plain_markdown,
    toggle_element_display,
)
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    wire_sortable_list,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


def _dark_fields(inp_type, *, vessel=0, current=0, vessel_misc=0,
                 river_misc=0, vr_base=0, vr_misc=0):
    """Render the DARK-only inputs (shown only when the type select is 'Dark').

    Returns the six input handles in a stable order:
    (vessel, current, vessel_misc, river_misc, vr_base, vr_misc).
    """
    container = ui.column().classes('w-full gap-1')
    container.bind_visibility_from(inp_type, 'value', value=MagicType.DARK.value)
    with container:
        with ui.row().classes('w-full gap-2'):
            d_vessel = ui.number("Vessel (base)", value=vessel, min=0, step=1).classes('flex-1').props('dense')
            d_current = ui.number("Current Dark", value=current, min=0, step=1).classes('flex-1').props('dense')
        with ui.row().classes('w-full gap-2'):
            d_vessel_misc = ui.number("Vessel misc", value=vessel_misc, step=1).classes('flex-1').props('dense')
            d_river_misc = ui.number("River misc", value=river_misc, step=1).classes('flex-1').props('dense')
        with ui.row().classes('w-full gap-2'):
            d_vr_base = ui.number("VR base", value=vr_base, step=1).classes('flex-1').props('dense')
            d_vr_misc = ui.number("VR misc", value=vr_misc, step=1).classes('flex-1').props('dense')
        ui.label("Dark spends on the sheet. River capacity = Vigor mod + River misc.").classes('text-xs text-gray-500')
    return d_vessel, d_current, d_vessel_misc, d_river_misc, d_vr_base, d_vr_misc


def _dark_params_from(d_vessel_misc, d_vr_base, d_vr_misc, d_river_misc) -> DarkParams:
    return DarkParams(
        vessel_misc=int(d_vessel_misc.value or 0),
        vr_base=int(d_vr_base.value or 0),
        vr_misc=int(d_vr_misc.value or 0),
        river_misc=int(d_river_misc.value or 0),
    )


def _render_magic_tab(state, cs, magic, _save, user=None):
    resources = magic.get("resources", [])
    spells = magic.get("spells", [])

    style_flags = state["vd"].get("style_flags", {})
    has_dark = any(r['magic_type'] == MagicType.DARK.value for r in resources)
    prepared_label = "River" if has_dark else "Prepared"

    # PSIONICS (Voidrunner), HACKING (GeneFunk 2090), EXPLOITS (Carbon 2185),
    # & FREEDIVER TALENTS/PROGRAMS (UM5 NeuroSpasta): data-driven vocabulary.
    vocab = resolve_magic_vocab(style_flags, resources)
    is_exploits = vocab["is_exploits"]
    is_hacking = vocab["is_hacking"]
    spell_noun = vocab["spell_noun"]
    dc_label = vocab["dc_label"]
    atk_label = vocab["atk_label"]
    resource_noun = vocab["resource_noun"]
    cast_label = vocab["cast_label"]
    school_label = vocab["school_label"]
    ritual_label = vocab["ritual_label"]
    attr_options = list(style_flags.get("attribute_order") or ["STR", "DEX", "CON", "INT", "WIS", "CHA"])
    if cs.vigor_enabled and "VIG" not in attr_options:
        attr_options.append("VIG")
    exploit_pool_label = style_flags.get("exploit_pool_label") or ""

    # Which resource expansions are open. Bound into page `state` so they survive
    # the `_save` re-render — otherwise spending a pool with +/- collapses the card
    # on every click.
    expanded = state.setdefault("magic_expanded", set())

    if not resources:
        empty_noun = "hacking" if is_hacking else "magic"
        ui.label(f"No {empty_noun} resources yet. Add one to start tracking {spell_noun.lower()}s.").classes('text-gray-500 italic text-sm py-2')

    for r in resources:
        rid = r['id']
        exp = ui.expansion(f"{r['name']} ({r['magic_type']})", icon='auto_awesome',
                           value=(rid in expanded)).classes('w-full border border-gray-700 rounded mb-1')
        exp.on_value_change(lambda e, k=rid: expanded.add(k) if e.value else expanded.discard(k))
        with exp:
            with ui.row().classes('gap-6 text-sm'):
                ui.label(f"Attribute: {r['attribute'] or '—'}").classes('text-gray-400')
                ui.label(f"{atk_label}: {_fmt_bonus(r['spell_attack_total'])}").classes('text-white')
                ui.label(f"{dc_label}: {r['spell_dc_total']}").classes('text-white')

            cur_list = r['current']
            max_list = r['maximum']
            mtype = r['magic_type']

            if isinstance(cur_list, list) and isinstance(max_list, list):
                # Spend/recover a single-pool resource (POINTS or DARK): clamp
                # current[0] to [0, cap] and persist against fresh state["cs"].
                def _pool_adjuster(target_id, cap):
                    async def _adj(delta):
                        updated = []
                        for mr in state["cs"].magic_resources:
                            d = mr.model_dump()
                            if mr.id == target_id and isinstance(d.get("current"), list) and d["current"]:
                                d["current"][0] = max(0, min(cap, d["current"][0] + delta))
                            updated.append(d)
                        await _save({"magic_resources": updated})
                    return _adj

                if mtype == MagicType.DARK.value:
                    dk = r.get('dark') or {}
                    vessel_total = dk.get('vessel_total', max_list[0] if max_list else 0)
                    with ui.row().classes('items-center gap-2 mt-1'):
                        ui.label(f"Dark: {cur_list[0] if cur_list else 0} / {vessel_total}").classes('text-gray-300 text-sm')
                        render_pm_adjuster(_pool_adjuster(rid, vessel_total))
                    with ui.row().classes('gap-4 mt-1'):
                        ui.label(f"River: {dk.get('river_total', 0)} spells").classes('text-gray-400 text-xs')
                        ui.label(f"VR: {dk.get('vr_total', 0)}").classes('text-gray-400 text-xs')
                elif mtype in (MagicType.POINTS.value, MagicType.PSIONICS.value):
                    if mtype == MagicType.PSIONICS.value:
                        pool_label = "Psi Points"
                    elif exploit_pool_label:
                        pool_label = exploit_pool_label
                    else:
                        pool_label = "Points"
                    with ui.row().classes('items-center gap-2 mt-1'):
                        ui.label(f"{pool_label}: {cur_list[0] if cur_list else 0} / {max_list[0] if max_list else 0}").classes('text-gray-300 text-sm')
                        render_pm_adjuster(_pool_adjuster(rid, max_list[0] if max_list else 0))
                else:
                    _render_slot_checkboxes(state, rid, cur_list, max_list, mtype, _save)

                # Reset restores the pool to full — for DARK that's vessel_total
                # (base + misc), otherwise the stored maximum.
                _dark_cap = (r.get('dark') or {}).get('vessel_total') if mtype == MagicType.DARK.value else None

                async def _reset_resource(target_id=rid, dark_cap=_dark_cap):
                    updated = []
                    for mr in state["cs"].magic_resources:
                        d = mr.model_dump()
                        if mr.id == target_id and isinstance(d.get("maximum"), list):
                            d["current"] = [dark_cap] if dark_cap is not None else list(d["maximum"])
                        updated.append(d)
                    await _save({"magic_resources": updated})
                ui.button("Reset", icon='restart_alt', on_click=_reset_resource
                          ).props('flat dense').classes('text-indigo-400 mt-1')

            er = r.get('extra_resource')
            if er:
                _RESET_LABELS = {"short": "Short rest", "long": "Long rest", "none": "Manual"}
                with ui.row().classes('w-full items-center gap-2 mt-1 border border-gray-700 rounded px-2 py-1'):
                    ui.label(f"{er['name']}:").classes('text-gray-400 text-sm')
                    ui.label(f"{er['current']} / {er['maximum']}").classes('text-white text-sm font-bold')
                    ui.label(f"({_RESET_LABELS.get(er['reset_on'], 'Manual')})").classes('text-gray-500 text-xs')

                    async def _er_adjust(delta: int, target_id=rid):
                        updated = []
                        for mr in state["cs"].magic_resources:
                            d = mr.model_dump()
                            if mr.id == target_id and d.get("extra_resource"):
                                d["extra_resource"]["current"] = max(0, min(
                                    d["extra_resource"]["maximum"],
                                    d["extra_resource"]["current"] + delta,
                                ))
                            updated.append(d)
                        await _save({"magic_resources": updated})

                    ui.button(icon='remove', on_click=lambda target_id=rid: _er_adjust(-1, target_id)).props('flat round dense size=sm')
                    ui.button(icon='add', on_click=lambda target_id=rid: _er_adjust(1, target_id)).props('flat round dense size=sm')

            with ui.row().classes('gap-1 mt-1'):
                ui.button("Edit", icon='edit', on_click=lambda target_id=rid: _open_edit_resource(state, _save, target_id, is_hacking=is_hacking, attr_options=attr_options)).props('flat dense color=primary')

                async def _rm_resource(target_id=rid):
                    updated = [mr.model_dump() for mr in state["cs"].magic_resources if mr.id != target_id]
                    expanded.discard(target_id)
                    await _save({"magic_resources": updated})
                ui.button("Remove", icon='delete', on_click=_rm_resource).props('flat dense color=negative')

    ui.button(f"Add {resource_noun}", icon='add', on_click=lambda: _open_add_resource(state, _save, resources, is_hacking=is_hacking, is_exploits=is_exploits, attr_options=attr_options)).props('unelevated color=indigo').classes('mt-2')

    if resources or spells:
        ui.separator()
        ui.label(f"{spell_noun}s").classes('text-sm text-gray-400 mt-2 mb-1')

        # Filter selections survive _save re-renders by living on `state`.
        # Local @ui.refreshable lets a checkbox toggle re-render the list
        # immediately without threading a refresh handle through the
        # features.py dispatcher.
        filt = state.setdefault(
            "spell_filters",
            {"prepared": False, "concentration": False, "ritual": False, "rare": False},
        )
        filt.setdefault("rare", False)
        show_rare_ui = is_a5e_style(cs.style) or any(s.get("rare") for s in spells)

        @ui.refreshable
        def _spells_section():
            sort_mode = getattr(state["cs"], "spell_sort", "level") or "level"
            if sort_mode not in SPELL_SORT_OPTIONS:
                sort_mode = "level"
            is_custom_sort = sort_mode == "custom"

            async def _on_sort_change(e):
                new_mode = e.value or "level"
                if new_mode == getattr(state["cs"], "spell_sort", "level"):
                    return
                await _save({"spell_sort": new_mode})

            async def _reorder_spells(new_ids: list[str]):
                cur_dicts = [s.model_dump() for s in state["cs"].spells]
                await _save({"spells": reorder_by_ordered_ids(cur_dicts, new_ids)})

            async def _reset_spell_order():
                cur_dicts = [s.model_dump() for s in state["cs"].spells]
                cur_dicts.sort(key=lambda s: (int(s.get("level") or 0), (s.get("name") or "").lower()))
                await _save({"spells": cur_dicts})

            with ui.row().classes('w-full items-center justify-between flex-wrap gap-2 mb-1'):
                with ui.row().classes('items-center gap-3 flex-wrap'):
                    ui.label("Filter:").classes('text-xs text-gray-500')
                    filter_defs = [
                        ("prepared", prepared_label),
                        ("concentration", "Concentration"),
                        ("ritual", ritual_label),
                    ]
                    if show_rare_ui and not is_hacking:
                        filter_defs.append(("rare", "Rare"))
                    for key, label in filter_defs:
                        def _on_change(e, k=key):
                            filt[k] = bool(e.value)
                            _spells_section.refresh()
                        ui.checkbox(label, value=filt[key], on_change=_on_change).props('dense')
                if len(spells) > 1:
                    with ui.row().classes('items-center gap-1'):
                        ui.label("Sort:").classes('text-xs text-gray-500')
                        ui.select(
                            SPELL_SORT_OPTIONS,
                            value=sort_mode,
                            on_change=_on_sort_change,
                        ).props('dense outlined dark options-dense').classes('w-36 text-xs')
                        if is_custom_sort:
                            ui.button(
                                "Reset",
                                icon='restart_alt',
                                on_click=_reset_spell_order,
                                color=None,
                            ).props('flat dense no-caps').classes('text-slate-400 text-xs').tooltip(
                                "Reset stored order to Level → Name"
                            )

            if not spells:
                ui.label(f"No {spell_noun.lower()}s added yet.").classes('text-gray-500 italic text-sm py-1')
            else:
                visible_spells = [
                    s for s in spells
                    if (not filt["prepared"]      or s.get("prepared"))
                    and (not filt["concentration"] or s.get("concentration"))
                    and (not filt["ritual"]        or s.get("ritual"))
                    and (not filt.get("rare")      or s.get("rare"))
                ]
                if not visible_spells:
                    ui.label(f"No {spell_noun.lower()}s match the active filters.").classes('text-gray-500 italic text-sm py-1')
                else:
                    sorted_spells = sort_spells_for_display(visible_spells, sort_mode)
                    spells_col = ui.column().classes('w-full gap-0')
                    spell_el_map: dict[int, str] = {}
                    for sp in sorted_spells:
                        sp_id = sp['id']
                        sp_name = sp['name']
                        with spells_col, ui.column().classes('w-full gap-0') as sp_wrap:
                            spell_el_map[sp_wrap.id] = sp_id
                            with ui.row().classes('w-full items-center border-b border-gray-800 py-1 gap-2'):
                                if is_custom_sort and len(sorted_spells) > 1:
                                    render_drag_handle()
                                # Whole info area toggles the extended view; the
                                # edit/delete buttons sit outside it so their
                                # clicks never reach the toggle.
                                info_row = ui.row().classes('flex-1 items-center gap-2 cursor-pointer no-wrap')
                                with info_row:
                                    level_lbl = "C" if sp['level'] == 0 else str(sp['level'])
                                    ui.label(level_lbl).classes('w-6 text-center text-xs text-gray-400')
                                    name_classes = 'text-sm flex-1'
                                    name_classes += ' text-white font-bold' if sp.get('prepared') else ' text-gray-300'
                                    ui.label(sp_name).classes(name_classes)
                                    if sp.get('rare'):
                                        ui.badge('Rare', color='amber-9').props('dense').tooltip('Rare Spell')
                                    if sp.get('ritual'):
                                        ui.badge('R', color='purple').props('dense')
                                    ui.label(sp.get('casting_time') or '—').classes('w-20 text-gray-400 text-xs')
                                    ui.label(sp.get('spell_range') or '—').classes('w-16 text-gray-400 text-xs')
                                    dur = sp.get('duration') or ''
                                    dur_display = f"Conc. {dur}" if sp.get('concentration') and dur else ('Conc.' if sp.get('concentration') else dur or '—')
                                    ui.label(dur_display).classes('w-24 text-gray-400 text-xs')
                                    ui.label(sp.get('resource_name') or '—').classes('w-24 text-gray-400 text-sm')
                                ui.button(icon='edit', on_click=lambda sid=sp_id: _open_edit_spell(state, _save, resources, sid, spell_noun=spell_noun, is_hacking=is_hacking)).props('flat round dense color=primary')
                                async def _rm_spell(sid=sp_id):
                                    updated = [s.model_dump() for s in state["cs"].spells if s.id != sid]
                                    await _save({"spells": updated})
                                ui.button(icon='delete', on_click=_rm_spell).props('flat round dense color=negative')
                            desc_row = ui.column().classes('w-full pl-8 py-1 gap-1 border-b border-gray-800').set_visibility(False)
                            with desc_row:
                                detail_rows = [
                                    ("Level", "Cantrip" if sp['level'] == 0 else str(sp['level'])),
                                    (school_label, sp.get('school')),
                                    (cast_label, sp.get('casting_time')),
                                    ("Range", sp.get('spell_range')),
                                    ("Duration", sp.get('duration')),
                                    ("Concentration", "Yes" if sp.get('concentration') else "No"),
                                    (ritual_label, "Yes" if sp.get('ritual') else "No"),
                                ]
                                if sp.get('rare'):
                                    detail_rows.append(("Rarity", "Rare"))
                                detail_rows.extend([
                                    ("Resource", sp.get('resource_name')),
                                    (prepared_label, "Yes" if sp.get('prepared') else "No"),
                                ])
                                render_detail_pairs(detail_rows)
                                render_plain_markdown(sp.get('description'))
                            info_row.on('click', lambda dr=desc_row: toggle_element_display(dr))
                    if is_custom_sort:
                        wire_sortable_list(spells_col, spell_el_map, _reorder_spells)

            ui.button(f"Add {spell_noun}", icon='add', on_click=lambda: _open_add_spell(state, _save, resources, user=user, spell_noun=spell_noun, is_hacking=is_hacking)).props('unelevated color=indigo').classes('mt-2')

        _spells_section()


def _open_add_resource(state, _save, resources, *, is_hacking: bool = False, is_exploits: bool = False, attr_options: list[str] | None = None):
    cs_init = state["cs"]
    attrs = list(attr_options or (["STR","DEX","CON","INT","WIS","CHA"] + (["VIG"] if cs_init.vigor_enabled else [])))
    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
        ui.label("Add Hacking Resource" if is_hacking else "Add Magic Resource").classes('text-lg font-bold mb-2 text-white')
        default_name = "Botnets" if is_exploits else ("Hacking" if is_hacking else "Spellcasting")
        inp_name = ui.input("Name", value=default_name).classes('w-full')
        inp_src  = ui.input("Source (class/feat/item)").classes('w-full')
        if is_exploits:
            default_type = MagicType.POINTS.value
        elif is_hacking:
            default_type = MagicType.HACKING.value
        else:
            default_type = MagicType.PERLEVEL.value
        inp_type = ui.select([t.value for t in MagicType], label="Resource Type" if is_hacking else "Magic Type", value=default_type).classes('w-full')
        default_attr = "TEC" if (is_exploits and "TEC" in attrs) else "INT"
        inp_attr = ui.select(attrs + [None], label="Attribute", value=default_attr).classes('w-full')
        with ui.row().classes('w-full gap-2'):
            inp_atk_misc = ui.number("Attack Misc", value=0, step=1).classes('flex-1').props('dense')
            inp_dc_misc  = ui.number("DC Misc",    value=0, step=1).classes('flex-1').props('dense')
        slots_container = ui.column().classes('w-full gap-0')
        slots_container.bind_visibility_from(inp_type, 'value', backward=lambda v: v != MagicType.DARK.value)
        with slots_container:
            if is_exploits:
                slots_label = "Botnet Uses (single number, e.g. 5)"
            elif is_hacking:
                slots_label = "Hack Slots L1–L5 (comma-separated, e.g. 2,0,0,0,0)"
            else:
                slots_label = "Slots (comma-separated, e.g. 4,2)"
            inp_slots = ui.input(slots_label, value="").classes('w-full')
            ui.label("SLOTS: one entry. PERLEVEL/HACKING: per level. SHADOWDARK/POINTS/PSIONICS: leave blank or single.").classes('text-xs text-gray-500')

        d_vessel, d_current, d_vessel_misc, d_river_misc, d_vr_base, d_vr_misc = _dark_fields(inp_type)

        # DARK casters are Vigor-powered: default the attribute to VIG when picked.
        def _default_dark_attr():
            if inp_type.value == MagicType.DARK.value and state["cs"].vigor_enabled:
                inp_attr.value = "VIG"
        inp_type.on_value_change(_default_dark_attr)

        # extra_resource is a general secondary pool (e.g. Sorcery Points); it is
        # redundant for DARK (which has its own vessel/river/VR), so hide it there.
        er_wrap = ui.column().classes('w-full gap-0')
        er_wrap.bind_visibility_from(inp_type, 'value', backward=lambda v: v != MagicType.DARK.value)
        with er_wrap:
            er_check = ui.checkbox("Add extra resource tracker (e.g. Sorcery Points)")
            er_container = ui.column().classes('w-full pl-4')
            er_container.set_visibility(False)
            with er_container:
                er_name = ui.input("Resource Name", placeholder="Sorcery Points").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-2 items-center'):
                    er_max = ui.number("Maximum", value=0, step=1, min=0).classes('flex-1').props('dense')
                    er_reset = ui.select(["short", "long", "none"], label="Recharges on", value="long").classes('flex-1').props('dense')

            def _toggle_er():
                er_container.set_visibility(er_check.value)
            er_check.on_value_change(_toggle_er)

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                raw = inp_slots.value.strip()
                slots = None
                if raw:
                    try:
                        slots = [int(x.strip()) for x in raw.split(",") if x.strip()]
                    except ValueError:
                        notify_error("Slots must be numbers"); return
                mt = MagicType(inp_type.value)
                extra = None
                if er_check.value:
                    er_n = (er_name.value or "").strip()
                    if not er_n:
                        notify_error("Resource name required"); return
                    er_m = max(0, int(er_max.value or 0))
                    extra = ExtraResource(
                        name=er_n,
                        current=er_m,
                        maximum=er_m,
                        reset_on=er_reset.value,
                    )
                if mt == MagicType.DARK:
                    cur_val = [int(d_current.value or 0)]
                    max_val = [int(d_vessel.value or 0)]
                    dark = _dark_params_from(d_vessel_misc, d_vr_base, d_vr_misc, d_river_misc)
                else:
                    cur_val, max_val, dark = slots, slots, None
                entry = MagicResource(
                    name=name,
                    source=(inp_src.value or "").strip(),
                    magic_type=mt,
                    attribute=inp_attr.value,
                    spell_attack_misc=int(inp_atk_misc.value or 0),
                    spell_dc_misc=int(inp_dc_misc.value or 0),
                    current=cur_val,
                    maximum=max_val,
                    extra_resource=extra,
                    dark=dark,
                )
                updated = [mr.model_dump() for mr in state["cs"].magic_resources] + [entry.model_dump()]
                await _save({"magic_resources": updated})
                dialog.close()

            ui.button("Add", on_click=_confirm).props('unelevated color=primary')
    dialog.open()


def _open_edit_resource(state, _save, resource_id, *, is_hacking: bool = False, attr_options: list[str] | None = None):
    cs_init = state["cs"]
    attrs = list(attr_options or (["STR","DEX","CON","INT","WIS","CHA"] + (["VIG"] if cs_init.vigor_enabled else [])))
    res_obj = next((mr for mr in cs_init.magic_resources if mr.id == resource_id), None)
    if not res_obj:
        return
    target_id = res_obj.id
    old_max = res_obj.maximum
    old_slots_str = ",".join(str(x) for x in old_max) if isinstance(old_max, list) else ""
    has_er = res_obj.extra_resource is not None
    _dk = res_obj.dark
    _dark_seed = dict(
        vessel=(old_max[0] if isinstance(old_max, list) and old_max else 0),
        current=(res_obj.current[0] if isinstance(res_obj.current, list) and res_obj.current else 0),
        vessel_misc=(_dk.vessel_misc if _dk else 0),
        river_misc=(_dk.river_misc if _dk else 0),
        vr_base=(_dk.vr_base if _dk else 0),
        vr_misc=(_dk.vr_misc if _dk else 0),
    )

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
        ui.label("Edit Hacking Resource" if is_hacking else "Edit Magic Resource").classes('text-lg font-bold mb-2 text-white')
        inp_name = ui.input("Name", value=res_obj.name).classes('w-full')
        inp_src  = ui.input("Source (class/feat/item)", value=res_obj.source or "").classes('w-full')
        inp_type = ui.select([t.value for t in MagicType], label="Magic Type", value=res_obj.magic_type.value if hasattr(res_obj.magic_type, 'value') else res_obj.magic_type).classes('w-full')
        inp_attr = ui.select(attrs + [None], label="Attribute", value=res_obj.attribute).classes('w-full')
        with ui.row().classes('w-full gap-2'):
            inp_atk_misc = ui.number("Attack Misc", value=res_obj.spell_attack_misc, step=1).classes('flex-1').props('dense')
            inp_dc_misc  = ui.number("DC Misc", value=res_obj.spell_dc_misc, step=1).classes('flex-1').props('dense')
        slots_container = ui.column().classes('w-full gap-0')
        slots_container.bind_visibility_from(inp_type, 'value', backward=lambda v: v != MagicType.DARK.value)
        with slots_container:
            inp_slots = ui.input("Slots (comma-separated, e.g. 4,2)", value=old_slots_str).classes('w-full')
            ui.label("SLOTS: one entry. PERLEVEL: per level. SHADOWDARK/POINTS/PSIONICS: leave blank or single.").classes('text-xs text-gray-500')

        d_vessel, d_current, d_vessel_misc, d_river_misc, d_vr_base, d_vr_misc = _dark_fields(inp_type, **_dark_seed)

        def _default_dark_attr():
            if inp_type.value == MagicType.DARK.value and state["cs"].vigor_enabled:
                inp_attr.value = "VIG"
        inp_type.on_value_change(_default_dark_attr)

        # extra_resource is redundant for DARK (its vessel/river/VR cover it) — hide there.
        er_wrap = ui.column().classes('w-full gap-0')
        er_wrap.bind_visibility_from(inp_type, 'value', backward=lambda v: v != MagicType.DARK.value)
        with er_wrap:
            er_check = ui.checkbox("Extra resource tracker", value=has_er)
            er_container = ui.column().classes('w-full pl-4')
            er_container.set_visibility(has_er)
            with er_container:
                er_name = ui.input("Resource Name", value=res_obj.extra_resource.name if has_er else "", placeholder="Sorcery Points").classes('w-full').props('dense')
                with ui.row().classes('w-full gap-2 items-center'):
                    er_max = ui.number("Maximum", value=res_obj.extra_resource.maximum if has_er else 0, step=1, min=0).classes('flex-1').props('dense')
                    er_reset = ui.select(["short", "long", "none"], label="Recharges on", value=res_obj.extra_resource.reset_on if has_er else "long").classes('flex-1').props('dense')

            def _toggle_er():
                er_container.set_visibility(er_check.value)
            er_check.on_value_change(_toggle_er)

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                raw = inp_slots.value.strip()
                new_slots = None
                if raw:
                    try:
                        new_slots = [int(x.strip()) for x in raw.split(",") if x.strip()]
                    except ValueError:
                        notify_error("Slots must be numbers"); return
                mt = MagicType(inp_type.value)
                extra = None
                if er_check.value:
                    er_n = (er_name.value or "").strip()
                    if not er_n:
                        notify_error("Resource name required"); return
                    er_m = max(0, int(er_max.value or 0))
                    old_er = res_obj.extra_resource
                    er_cur = old_er.current if old_er and old_er.maximum == er_m else er_m
                    extra = ExtraResource(
                        name=er_n,
                        current=er_cur,
                        maximum=er_m,
                        reset_on=er_reset.value,
                    )
                if mt == MagicType.DARK:
                    cur_val = [int(d_current.value or 0)]
                    max_val = [int(d_vessel.value or 0)]
                    dark = _dark_params_from(d_vessel_misc, d_vr_base, d_vr_misc, d_river_misc)
                else:
                    cur_val = new_slots if new_slots != old_max else res_obj.current
                    max_val = new_slots
                    dark = None
                entry = MagicResource(
                    id=target_id,
                    name=name,
                    source=(inp_src.value or "").strip(),
                    magic_type=mt,
                    attribute=inp_attr.value,
                    spell_attack_misc=int(inp_atk_misc.value or 0),
                    spell_dc_misc=int(inp_dc_misc.value or 0),
                    current=cur_val,
                    maximum=max_val,
                    extra_resource=extra,
                    dark=dark,
                )
                cur_cs = state["cs"]
                updated = [
                    entry.model_dump() if mr.id == target_id else mr.model_dump()
                    for mr in cur_cs.magic_resources
                ]
                updates = {"magic_resources": updated}
                old_name = res_obj.name
                if name != old_name:
                    updated_spells = []
                    for sp in cur_cs.spells:
                        d = sp.model_dump()
                        if d.get("resource_name") == old_name:
                            d["resource_name"] = name
                        updated_spells.append(d)
                    updates["spells"] = updated_spells
                await _save(updates)
                dialog.close()

            ui.button("Save", on_click=_confirm).props('unelevated color=primary')
    dialog.open()


async def _open_add_spell(state, _save, resources, user=None, *, spell_noun: str = "Spell", is_hacking: bool = False):
    cur_style = state["cs"].style
    compat_styles = compatible_catalog_styles(cur_style, "spells")
    owner_id = user.id if user else None
    async with service_session() as session:
        lib_rows = list(await list_spells(session, [cur_style], owner_id=owner_id))

    selected_school = {"value": ""}

    with ui.dialog() as dialog, ui.card().classes('w-full max-w-xl').style(DIALOG_CARD_STYLE):
        ui.label(f"Add {spell_noun}").classes('text-lg font-bold mb-2 text-white')

        lib_map: dict[str, object] = {}
        loaded_rows: list = list(lib_rows)

        def _spell_books(rows) -> dict[str, str]:
            books = sorted({(getattr(r, "reference", None) or "").strip() for r in rows if (getattr(r, "reference", None) or "").strip()})
            opts = {"__all__": f"All Source Books ({len(books)})" if books else "All Source Books"}
            for b in books:
                opts[b] = b
            return opts

        def _build_spell_map(
            rows,
            want_book: str,
            want_level: str,
            want_class: str,
            want_school: str,
            want_rarity: str,
            multi_sys: bool,
        ) -> list[str]:
            lib_map.clear()
            filtered = filter_spell_catalog_rows(
                rows,
                book=want_book,
                level=want_level,
                spell_class=want_class,
                school=want_school,
                rarity=want_rarity,
            )
            name_counts: dict[str, int] = {}
            for r in filtered:
                name_counts[r.name] = name_counts.get(r.name, 0) + 1
            distinct_books = {(getattr(r, "reference", None) or "").strip() for r in filtered if (getattr(r, "reference", None) or "").strip()}
            show_ref = multi_sys or len(distinct_books) > 1
            for r in filtered:
                lbl = format_spell_picker_label(
                    r,
                    show_ref=show_ref,
                    name_is_ambiguous=name_counts.get(r.name, 0) > 1,
                    multi_sys=multi_sys,
                    style_short_label=short_label_for_style(r.source) if getattr(r, "source", None) else "",
                )
                if lbl in lib_map:
                    n = 2
                    while f"{lbl} [{n}]" in lib_map:
                        n += 1
                    lbl = f"{lbl} [{n}]"
                lib_map[lbl] = r
            return ["Custom…"] + list(lib_map.keys())

        systems_sel = None
        book_sel = None
        level_sel = None
        class_sel = None
        school_sel = None
        rarity_sel = None
        lib_select = None
        if lib_rows or len(compat_styles) > 1:
            with ui.row().classes("w-full gap-2 items-center mb-1 flex-wrap"):
                if len(compat_styles) > 1:
                    systems_sel = ui.select(
                        options={s.value: short_label_for_style(s) for s in compat_styles},
                        value=[cur_style.value],
                        multiple=True,
                        label="Rule Systems",
                    ).props("dense outlined dark options-dense use-chips").classes("flex-1 min-w-[160px]")
                book_sel = ui.select(
                    options=_spell_books(loaded_rows),
                    value="__all__",
                    label="Source Book",
                ).props("dense outlined dark options-dense").classes("flex-1 min-w-[150px]")

            has_rare_rows = any(bool(getattr(r, "rare", False)) for r in loaded_rows) or is_a5e_style(cur_style)
            with ui.row().classes("w-full gap-2 items-center mb-1 flex-wrap"):
                level_sel = ui.select(
                    options=extract_spell_levels(loaded_rows),
                    value="__all__",
                    label="Level",
                ).props("dense outlined dark options-dense").classes("flex-1 min-w-[105px]")
                class_opts = extract_spell_classes(loaded_rows)
                class_sel = ui.select(
                    options=class_opts,
                    value="__all__",
                    label="Class",
                ).props("dense outlined dark options-dense").classes("flex-1 min-w-[115px]")
                if len(class_opts) <= 1:
                    class_sel.set_visibility(False)
                school_opts = extract_spell_schools(loaded_rows)
                school_sel = ui.select(
                    options=school_opts,
                    value="__all__",
                    label="School",
                ).props("dense outlined dark options-dense").classes("flex-1 min-w-[115px]")
                if len(school_opts) <= 1:
                    school_sel.set_visibility(False)
                if not is_hacking:
                    rarity_sel = ui.select(
                        options={
                            "standard": "Standard Only",
                            "all": "All (Incl. Rare)",
                            "rare": "Rare Only",
                        },
                        value="standard",
                        label="Rarity",
                    ).props("dense outlined dark options-dense").classes("flex-1 min-w-[125px]")
                    if not has_rare_rows:
                        rarity_sel.set_visibility(False)

            init_opts = _build_spell_map(loaded_rows, "__all__", "__all__", "__all__", "__all__", "standard", False)
            lib_select = ui.select(
                options=init_opts,
                value="Custom…",
                with_input=True,
                label=f"Pick from Library ({len(init_opts) - 1} matching)",
            ).props('dense outlined dark').classes('w-full mb-2')

            def _refresh_spell_options(_=None):
                want_book = book_sel.value if book_sel is not None else "__all__"
                want_level = level_sel.value if level_sel is not None else "__all__"
                want_class = class_sel.value if class_sel is not None else "__all__"
                want_school = school_sel.value if school_sel is not None else "__all__"
                want_rarity = rarity_sel.value if (rarity_sel is not None and rarity_sel.visible) else "standard"
                multi_sys = systems_sel is not None and len(systems_sel.value or []) > 1
                opts = _build_spell_map(
                    loaded_rows,
                    want_book,
                    want_level,
                    want_class,
                    want_school,
                    want_rarity,
                    multi_sys,
                )
                lib_select.options = opts
                lib_select.props(f'label="Pick from Library ({len(opts) - 1} matching)"')
                if lib_select.value not in opts:
                    lib_select.value = "Custom…"
                lib_select.update()

            for _ctl in (book_sel, level_sel, class_sel, school_sel, rarity_sel):
                if _ctl is not None:
                    _ctl.on_value_change(_refresh_spell_options)

            if systems_sel is not None:
                async def _on_spell_sys_change(_=None):
                    vals = list(systems_sel.value or [])
                    chosen = [SheetStyle(v) for v in vals if v in {s.value for s in compat_styles}] or [cur_style]
                    async with service_session() as session:
                        loaded_rows[:] = list(await list_spells(session, chosen, owner_id=owner_id))
                    for sel, opts_fn in (
                        (book_sel, _spell_books),
                        (level_sel, extract_spell_levels),
                        (class_sel, extract_spell_classes),
                        (school_sel, extract_spell_schools),
                    ):
                        if sel is not None:
                            new_opts = opts_fn(loaded_rows)
                            sel.options = new_opts
                            if sel.value not in new_opts:
                                sel.value = "__all__"
                            if sel in (class_sel, school_sel):
                                sel.set_visibility(len(new_opts) > 1)
                            sel.update()
                    if rarity_sel is not None:
                        any_rare = any(bool(getattr(r, "rare", False)) for r in loaded_rows) or any(
                            is_a5e_style(s) for s in chosen
                        )
                        rarity_sel.set_visibility(any_rare)
                        if not any_rare:
                            rarity_sel.value = "standard"
                        rarity_sel.update()
                    _refresh_spell_options()

                systems_sel.on_value_change(_on_spell_sys_change)

        inp_name   = ui.input("Name").classes('w-full')
        inp_level  = ui.number(
            "Level (1–5)" if is_hacking else "Level (0=cantrip)",
            value=1 if is_hacking else 0,
            min=0,
            max=5 if is_hacking else 9,
            step=1,
        ).classes('w-full').props('dense')
        inp_desc   = ui.textarea("Description").classes('w-full').props('rows=3')
        inp_cast   = ui.input("Launch Time" if is_hacking else "Casting Time").classes('w-full').props('dense')
        with ui.row().classes('w-full gap-2'):
            inp_range  = ui.input("Range").classes('flex-1').props('dense')
            inp_dur    = ui.input("Duration").classes('flex-1').props('dense')
        with ui.row().classes('w-full gap-4'):
            inp_ritual = ui.checkbox("Take Your Time (Software)" if is_hacking else "Ritual")
            inp_conc   = ui.checkbox("Concentration")
            inp_rare   = ui.checkbox("Rare")
            if is_hacking:
                inp_rare.set_visibility(False)
        resource_names = [r['name'] for r in resources]
        inp_res    = ui.select(resource_names + [None], label="Resource", value=resource_names[0] if resource_names else None).classes('w-full')
        _prep_label = "River" if any(r.get('magic_type') == MagicType.DARK.value for r in resources) else "Prepared"
        inp_prep   = ui.checkbox(_prep_label)

        if lib_select is not None:
            def _on_lib_pick(_=None):
                row = lib_map.get(lib_select.value)
                if row is None:
                    selected_school["value"] = ""
                    inp_rare.set_value(False)
                    return
                inp_name.set_value(row.name)
                raw_lvl = normalize_spell_level(row.level)
                try:
                    lvl_num = int(raw_lvl) if raw_lvl.isdigit() else 0
                except ValueError:
                    lvl_num = 0
                inp_level.set_value(max(0, min(9, lvl_num)))
                selected_school["value"] = (row.school or "").strip()
                inp_desc.set_value(row.description or "")
                inp_cast.set_value(row.casting_time or "")
                inp_range.set_value(row.range or "")
                inp_dur.set_value(row.duration or "")
                inp_ritual.set_value(bool(row.ritual))
                inp_conc.set_value(bool(row.concentration))
                inp_rare.set_value(bool(getattr(row, "rare", False)))

            lib_select.on_value_change(_on_lib_pick)

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                entry = CharacterSpell(
                    name=name,
                    level=int(inp_level.value or 0),
                    school=selected_school["value"],
                    description=(inp_desc.value or "").strip(),
                    casting_time=(inp_cast.value or "").strip(),
                    spell_range=(inp_range.value or "").strip(),
                    duration=(inp_dur.value or "").strip(),
                    ritual=bool(inp_ritual.value),
                    concentration=bool(inp_conc.value),
                    rare=bool(inp_rare.value),
                    resource_name=inp_res.value,
                    prepared=bool(inp_prep.value),
                )
                updated = [s.model_dump() for s in state["cs"].spells] + [entry.model_dump()]
                await _save({"spells": updated})
                dialog.close()

            ui.button("Add", on_click=_confirm).props('unelevated color=primary')
    dialog.open()


def _open_edit_spell(state, _save, resources, spell_id, *, spell_noun: str = "Spell", is_hacking: bool = False):
    spell_obj = next((s for s in state["cs"].spells if s.id == spell_id), None)
    if not spell_obj:
        return
    target_id = spell_obj.id
    with ui.dialog() as dialog, ui.card().classes('w-full max-w-md').style(DIALOG_CARD_STYLE):
        ui.label(f"Edit {spell_noun}").classes('text-lg font-bold mb-2 text-white')
        inp_name   = ui.input("Name", value=spell_obj.name).classes('w-full')
        inp_level  = ui.number(
            "Level (1–5)" if is_hacking else "Level (0=cantrip)",
            value=spell_obj.level,
            min=0,
            max=5 if is_hacking else 9,
            step=1,
        ).classes('w-full').props('dense')
        inp_desc   = ui.textarea("Description", value=spell_obj.description or "").classes('w-full').props('rows=3')
        inp_cast   = ui.input("Launch Time" if is_hacking else "Casting Time", value=spell_obj.casting_time or "").classes('w-full').props('dense')
        with ui.row().classes('w-full gap-2'):
            inp_range  = ui.input("Range", value=spell_obj.spell_range or "").classes('flex-1').props('dense')
            inp_dur    = ui.input("Duration", value=spell_obj.duration or "").classes('flex-1').props('dense')
        with ui.row().classes('w-full gap-4'):
            inp_ritual = ui.checkbox("Take Your Time (Software)" if is_hacking else "Ritual", value=spell_obj.ritual)
            inp_conc   = ui.checkbox("Concentration", value=spell_obj.concentration)
            inp_rare   = ui.checkbox("Rare", value=bool(getattr(spell_obj, "rare", False)))
            if is_hacking:
                inp_rare.set_visibility(False)
        resource_names = [r['name'] for r in resources]
        options = list(resource_names)
        if spell_obj.resource_name and spell_obj.resource_name not in options:
            options.append(spell_obj.resource_name)
        options.append(None)
        inp_res    = ui.select(options, label="Resource", value=spell_obj.resource_name).classes('w-full')
        _prep_label = "River" if any(r.get('magic_type') == MagicType.DARK.value for r in resources) else "Prepared"
        inp_prep   = ui.checkbox(_prep_label, value=spell_obj.prepared)

        with ui.row().classes('w-full justify-end gap-2 mt-4'):
            ui.button("Cancel", on_click=dialog.close, color=None).props('flat').classes('text-slate-400')

            async def _confirm():
                name = inp_name.value.strip()
                if not name:
                    notify_error("Name required"); return
                entry = CharacterSpell(
                    id=target_id,
                    name=name,
                    level=int(inp_level.value or 0),
                    school=spell_obj.school,
                    description=(inp_desc.value or "").strip(),
                    casting_time=(inp_cast.value or "").strip(),
                    spell_range=(inp_range.value or "").strip(),
                    duration=(inp_dur.value or "").strip(),
                    ritual=bool(inp_ritual.value),
                    concentration=bool(inp_conc.value),
                    rare=bool(inp_rare.value),
                    resource_name=inp_res.value,
                    prepared=bool(inp_prep.value),
                )
                updated = [
                    entry.model_dump() if s.id == target_id else s.model_dump()
                    for s in state["cs"].spells
                ]
                await _save({"spells": updated})
                dialog.close()

            ui.button("Save", on_click=_confirm).props('unelevated color=primary')
    dialog.open()
