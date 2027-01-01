from nicegui import ui

from app.ui.components.sheet.helpers import make_toggle_handler
from app.ui.theme import SHEET_CARD_CLASSES, SHEET_TILE_CLASSES


def _render_defenses(state, char_id, user, _save):
    @ui.refreshable
    def _section():
        top = state["vd"].get("top_bar", {})
        combat = state["vd"].get("combat", {})
        style_flags = state["vd"].get("style_flags", {})
        show_dr = bool(style_flags.get("show_damage_reduction", False))
        dr_label = style_flags.get("dr_label") or "Damage Reduction (DR)"
        shield_noun = (style_flags.get("shield_noun") or "shield").lower()
        use_blood_tox = bool(style_flags.get("use_blood_toxicity", False))
        btox = state["vd"].get("blood_toxicity", {})
        show_extra_senses = bool(style_flags.get("show_extra_senses", False))
        sense_options = style_flags.get("extra_sense_options") or []
        speed_unit = style_flags.get("speed_unit", "")
        show_speed_modes = bool(style_flags.get("show_speed_modes", True))
        dr_bd = state["vd"].get("dr_breakdown", {})
        cs = state["cs"]
        is_editing = [False]

        with ui.card().classes(f'w-full flex-1 min-w-[260px] {SHEET_CARD_CLASSES}'):
            with ui.row().classes('w-full items-center justify-between'):
                ui.label("Defenses").classes('text-xl font-bold text-white tracking-tight')
                edit_btn = ui.button(icon='edit', color=None).props('flat round dense size=sm').classes('text-slate-400 hover:text-white')

            display_col = ui.column().classes('w-full gap-1.5')
            edit_col = ui.column().classes('w-full gap-2')

            ac_bd = state["vd"].get('ac_breakdown', {})

            with display_col:
                ac_subline = (
                    f"{ac_bd.get('base', 0)} base"
                    f" + {ac_bd.get('dex', 0)} DEX"
                    + (f" + {ac_bd.get('shield', 0)} {shield_noun}" if ac_bd.get('shield') else "")
                    + (f" + {ac_bd.get('misc', 0)} misc" if ac_bd.get('misc') else "")
                ) if ac_bd else None

                armor_pen = state["vd"].get("armor_penalties") or {}
                eff_speed = top.get("speed", cs.speed)
                speed_display = top.get("speed_display") or (
                    f"{eff_speed} {speed_unit}".strip() if speed_unit else str(eff_speed)
                )
                has_extra_speeds = bool(top.get("has_extra_speeds"))
                speed_penalized = bool(armor_pen.get("speed_penalty"))
                speed_tooltip = armor_pen.get("speed_tooltip") or ""

                # Top quick-glance stat tiles (AC / DR / INIT)
                tile_items = [
                    ("AC", str(top.get('ac', 10)), "text-sky-300", ac_subline or ""),
                ]
                if show_dr:
                    dr_tip = ""
                    if dr_bd and (dr_bd.get("base") or dr_bd.get("misc")):
                        dr_src = f" ({dr_bd['base_source']})" if dr_bd.get("base_source") else ""
                        dr_tip = f"DR: {dr_bd.get('base', 0)}{dr_src}" + (
                            f" + {dr_bd.get('misc', 0)} misc" if dr_bd.get("misc") else ""
                        )
                    tile_items.append(("DR", str(dr_bd.get("total", 0)), "text-lime-300", dr_tip))
                tile_items.append(("INIT", str(top.get('initiative', '+0')), "text-amber-300", "Initiative bonus"))

                cols_cls = "grid-cols-3" if len(tile_items) == 3 else "grid-cols-2"
                with ui.element('div').classes(f'w-full grid {cols_cls} gap-2'):
                    for t_lbl, t_val, t_cls, t_tip in tile_items:
                        tile = ui.column().classes(
                            f'items-center p-2 gap-0 {SHEET_TILE_CLASSES} border-b' + (' cursor-help' if t_tip else '')
                        )
                        if t_tip:
                            tile.tooltip(t_tip)
                        with tile:
                            ui.label(t_lbl).classes('text-[10px] font-bold uppercase tracking-wider text-slate-400')
                            ui.label(t_val).classes(f'text-xl font-extrabold leading-tight {t_cls}')

                speed_val_cls = (
                    "text-amber-300 font-semibold text-sm cursor-help"
                    if speed_penalized
                    else "text-slate-100 text-sm"
                )
                if has_extra_speeds:
                    speed_val_cls += " text-right flex-1"

                rows = []
                if show_dr:
                    rows.append((dr_label, str(dr_bd.get("total", 0)), "text-lime-300 font-semibold text-sm", ""))
                if use_blood_tox and btox:
                    bt_txt = f"{btox.get('current', 0)} / {btox.get('basic_limit', 2)}"
                    if btox.get("status") and btox["status"] != "Safe":
                        bt_txt += f" ({btox['status']})"
                    rows.append(("Blood Toxicity", bt_txt, "text-amber-300 text-sm font-medium", ""))
                rows.extend([
                    ("Speed", speed_display, speed_val_cls, speed_tooltip),
                    ("Conditions", ', '.join(top.get('conditions', [])) or 'None', "text-slate-200 text-sm text-right", ""),
                ])
                for label, val, val_cls, tip in rows:
                    with ui.row().classes('w-full justify-between items-start gap-2 border-b border-slate-800/80 py-1.5'):
                        ui.label(label).classes('text-xs font-medium text-slate-400 shrink-0')
                        v_lbl = ui.label(val).classes(val_cls or 'text-slate-100 text-sm')
                        if tip:
                            v_lbl.tooltip(tip)

                if armor_pen.get("stealth_disadvantage"):
                    with ui.row().classes('w-full justify-between items-center border-b border-slate-800/80 py-1.5'):
                        ui.label("Stealth").classes('text-xs font-medium text-slate-400')
                        st_b = ui.badge("Disadvantage", color="amber-4").props("outline").classes("text-[11px]")
                        if armor_pen.get("stealth_tooltip"):
                            st_b.tooltip(armor_pen["stealth_tooltip"])

                override_notes = []
                if cs.ignore_armor_str_penalty:
                    override_notes.append("Ignore armor STR speed penalty")
                if cs.ignore_armor_stealth_disadv:
                    override_notes.append("Ignore armor Stealth disadvantage")
                if override_notes:
                    with ui.row().classes('w-full justify-between items-center border-b border-slate-800/80 py-1.5'):
                        ui.label("Armor Overrides").classes('text-slate-400 text-xs')
                        ui.label(", ".join(override_notes)).classes('text-slate-300 text-xs text-right flex-1')

                if show_extra_senses:
                    checked_senses = combat.get("extra_senses") or []
                    with ui.column().classes('w-full gap-0 border-b border-slate-800/80 py-1.5'):
                        ui.label("Extra Senses:").classes('text-xs font-medium text-slate-400')
                        ui.label(', '.join(checked_senses) if checked_senses else 'None').classes('text-slate-100 text-sm pl-2')

                if top.get('inspiration') is not None:
                    async def _toggle_inspiration(e):
                        await _save({"inspiration": bool(e.value)})
                    with ui.row().classes('w-full justify-between items-center border-b border-slate-800/80 py-1.5'):
                        ui.label("Inspiration").classes('text-xs font-medium text-slate-400')
                        ui.checkbox(value=bool(top.get('inspiration')), on_change=_toggle_inspiration).props('dense color=amber-6')

                for def_label, def_val in [
                    ("Resistances", combat.get("resistances", "")),
                    ("Immunities", combat.get("immunities", "")),
                    ("Vulnerabilities", combat.get("vulnerabilities", "")),
                ]:
                    if def_val:
                        with ui.row().classes('w-full justify-between gap-2 border-b border-slate-800/80 py-1.5'):
                            ui.label(def_label).classes('text-xs font-medium text-slate-400 shrink-0')
                            ui.label(def_val).classes('text-slate-100 text-sm text-right')

                if ac_subline:
                    ui.label(f"AC: {ac_subline}").classes('text-slate-500 text-[11px] italic')
                if show_dr and dr_bd and (dr_bd.get("base") or dr_bd.get("misc")):
                    dr_src = f" ({dr_bd['base_source']})" if dr_bd.get("base_source") else ""
                    dr_sub = f"DR: {dr_bd.get('base', 0)}{dr_src}" + (
                        f" + {dr_bd.get('misc', 0)} misc" if dr_bd.get("misc") else ""
                    )
                    ui.label(dr_sub).classes('text-slate-500 text-[11px] italic')

            with edit_col:
                armor_locked = bool(ac_bd.get('armor_locked'))
                with ui.row().classes('w-full gap-2'):
                    ac_base = ui.number("AC Base", value=cs.ac.base, step=1, min=0).classes('flex-1').props('dense outlined dark')
                    ac_misc = ui.number("AC Misc", value=cs.ac.misc, step=1).classes('flex-1').props('dense outlined dark')
                if armor_locked:
                    ac_base.props('readonly')
                    ui.label(f"Base locked by equipped armor: {ac_bd.get('armor_name')}").classes('text-slate-500 text-xs italic')
                dr_misc_inp = None
                if show_dr:
                    dr_misc_inp = ui.number("DR Misc", value=cs.dr_misc or 0, step=1).classes('w-full').props('dense outlined dark')
                    if dr_bd.get("base_source"):
                        ui.label(f"Base DR {dr_bd.get('base', 0)} from {dr_bd['base_source']}").classes('text-slate-500 text-xs italic')
                btox_misc_inp = None
                if use_blood_tox:
                    btox_misc_inp = ui.number(
                        "Blood Tox Limit Misc (e.g. +2 Lukolite)",
                        value=cs.blood_tox_limit_misc or 0,
                        step=1,
                    ).classes('w-full').props('dense outlined dark')
                init_misc = ui.number("Initiative Misc", value=cs.initiative.misc, step=1).classes('w-full').props('dense outlined dark')
                speed_step = 1 if speed_unit == "m" else 5
                speed_swim_inp = None
                speed_climb_inp = None
                speed_fly_inp = None
                speed_custom_lbl_inp = None
                speed_custom_inp = None
                if show_speed_modes:
                    speed_header = f"Speeds ({speed_unit})" if speed_unit else "Speeds"
                    ui.label(speed_header).classes('text-xs font-semibold uppercase tracking-wider text-slate-400 mt-1')
                    with ui.element('div').classes('grid grid-cols-2 gap-2 w-full'):
                        speed_inp = ui.number("Walking", value=cs.speed, step=speed_step, min=0).classes('w-full').props('dense outlined dark')
                        speed_swim_inp = ui.number("Swimming", value=cs.speed_swim, step=speed_step, min=0).classes('w-full').props('dense outlined dark')
                        speed_climb_inp = ui.number("Climbing", value=cs.speed_climb, step=speed_step, min=0).classes('w-full').props('dense outlined dark')
                        speed_fly_inp = ui.number("Flying", value=cs.speed_fly, step=speed_step, min=0).classes('w-full').props('dense outlined dark')
                        speed_custom_lbl_inp = ui.input(
                            "Custom Mode",
                            value=cs.speed_custom_label,
                            placeholder="e.g. Burrow, Hover",
                        ).classes('w-full').props('dense outlined dark')
                        speed_custom_inp = ui.number("Custom Speed", value=cs.speed_custom, step=speed_step, min=0).classes('w-full').props('dense outlined dark')
                else:
                    speed_label = f"Base Speed ({speed_unit})" if speed_unit else "Base Speed"
                    speed_inp = ui.number(speed_label, value=cs.speed, step=speed_step, min=0).classes('w-full').props('dense outlined dark')
                if armor_pen.get("speed_penalty"):
                    ui.label(armor_pen["speed_tooltip"]).classes('text-amber-300 text-xs italic')
                cond_inp  = ui.input("Conditions (comma-separated)", value=', '.join(cs.conditions)).classes('w-full').props('dense outlined dark')
                sense_boxes: dict[str, object] = {}
                if show_extra_senses and sense_options:
                    cur_senses = set(cs.extra_senses or [])
                    ui.label("Extra Senses").classes('text-xs font-semibold uppercase tracking-wider text-slate-400 mt-1')
                    with ui.row().classes('w-full flex-wrap gap-x-3 gap-y-0'):
                        for s_name in sense_options:
                            sense_boxes[s_name] = ui.checkbox(s_name, value=(s_name in cur_senses)).props('dense')
                res_inp = ui.input("Resistances", value=cs.resistances).classes('w-full').props('dense outlined dark')
                imm_inp = ui.input("Immunities", value=cs.immunities).classes('w-full').props('dense outlined dark')
                vul_inp = ui.input("Vulnerabilities", value=cs.vulnerabilities).classes('w-full').props('dense outlined dark')
                has_any_override = bool(cs.ignore_armor_str_penalty) or bool(cs.ignore_armor_stealth_disadv)
                with ui.expansion(
                    "Armor Penalty Overrides",
                    icon="shield",
                    value=has_any_override,
                ).props("dense").classes("w-full mt-1 border border-slate-700/70 bg-[#141420] rounded-lg text-xs text-slate-300"):
                    ignore_str_cb = ui.checkbox(
                        "Ignore armor STR speed penalty (e.g. Dwarf)",
                        value=bool(cs.ignore_armor_str_penalty),
                    ).props("dense")
                    ignore_stealth_cb = ui.checkbox(
                        "Ignore armor Stealth disadvantage (e.g. Medium Armor Master)",
                        value=bool(cs.ignore_armor_stealth_disadv),
                    ).props("dense")

                async def _save_defenses():
                    updates = {
                        "ac":         {"base": int(ac_base.value or 10), "misc": int(ac_misc.value or 0)},
                        "initiative": {"base": 0, "misc": int(init_misc.value or 0)},
                        "speed":      max(0, int(speed_inp.value or 0)),
                        "conditions": [c.strip() for c in cond_inp.value.split(",") if c.strip()],
                        "resistances": (res_inp.value or "").strip(),
                        "immunities": (imm_inp.value or "").strip(),
                        "vulnerabilities": (vul_inp.value or "").strip(),
                        "ignore_armor_str_penalty": bool(ignore_str_cb.value),
                        "ignore_armor_stealth_disadv": bool(ignore_stealth_cb.value),
                    }
                    if show_speed_modes and speed_swim_inp is not None:
                        updates.update({
                            "speed_swim": max(0, int(speed_swim_inp.value or 0)),
                            "speed_climb": max(0, int(speed_climb_inp.value or 0)),
                            "speed_fly": max(0, int(speed_fly_inp.value or 0)),
                            "speed_custom_label": (speed_custom_lbl_inp.value or "").strip()[:40],
                            "speed_custom": max(0, int(speed_custom_inp.value or 0)),
                        })
                    if dr_misc_inp is not None:
                        updates["dr_misc"] = int(dr_misc_inp.value or 0)
                    if btox_misc_inp is not None:
                        updates["blood_tox_limit_misc"] = int(btox_misc_inp.value or 0)
                    if show_extra_senses and sense_boxes:
                        updates["extra_senses"] = [s for s in sense_options if sense_boxes[s].value]
                    await _save(updates)

                ui.button("Save", on_click=_save_defenses, color="primary").props('unelevated no-caps').classes('mt-2 w-full rounded-lg')

            edit_col.set_visibility(False)
            edit_btn.on_click(make_toggle_handler(is_editing, display_col, edit_col, edit_btn))

    _section()
    return _section
