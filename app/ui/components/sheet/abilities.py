from nicegui import ui

from app.ui.components.sheet.helpers import _PROF_ICONS, _fmt_bonus, make_toggle_handler
from app.ui.theme import SHEET_CARD_CLASSES, SHEET_TILE_CLASSES


def _render_abilities(state, char_id, user, _save):

    @ui.refreshable
    def _section():
        attrs = state["vd"].get("attributes", [])
        is_editing = [False]
        score_inputs = {}
        save_prof_state = {}
        save_misc_inputs = {}

        with ui.card().classes(f'w-full flex-[2] min-w-[380px] {SHEET_CARD_CLASSES}'):
            with ui.row().classes('w-full items-center justify-between'):
                ui.label("Abilities & Saves").classes('text-xl font-bold text-white tracking-tight')
                edit_btn = ui.button(icon='edit', color=None).props('flat round dense size=sm').classes('text-slate-400 hover:text-white')

            display_col = ui.column().classes('w-full gap-0')
            edit_col = ui.column().classes('w-full gap-2')

            with display_col:
                # 3x2 (or 2x3 on small screens; wraps cleanly for 7th attr like VIG) ability tiles.
                # Each tile uses `ui.row()` with vertical flex direction so E2E semantic locators
                # (`card.locator("div.row").filter(has=page.locator("div", has_text=r"^STR$"))`)
                # match the complete tile containing score, modifier, and save bonus.
                with ui.element('div').classes('w-full grid grid-cols-2 sm:grid-cols-3 gap-2.5'):
                    for a in attrs:
                        has_save = a.get('has_save', True)
                        save_label = a.get('save_label') or 'Save'
                        si, sc = _PROF_ICONS.get(a['save_proficiency'], ("○", "text-slate-500"))
                        prof_active = a['save_proficiency'] > 0
                        tile_border = 'border-indigo-500/50' if prof_active else 'border-slate-700/70'
                        with ui.row().classes(
                            f'w-full {SHEET_TILE_CLASSES} {tile_border} p-2.5 gap-1 items-center justify-between '
                            'hover:border-indigo-500/60 transition-colors'
                        ).style('flex-direction: column;'):
                            with ui.row().classes('w-full items-center justify-between no-wrap'):
                                ui.label(a['label']).classes('text-xs font-bold tracking-wider text-indigo-300')
                                ui.label(str(a['total'])).classes(
                                    'text-xs font-mono font-semibold px-1.5 py-0.5 rounded bg-slate-800/90 text-slate-200 border border-slate-700/60'
                                )

                            mod_val = a['modifier']
                            mod_cls = 'text-emerald-300' if mod_val > 0 else ('text-rose-300' if mod_val < 0 else 'text-white')
                            ui.label(_fmt_bonus(mod_val)).classes(f'text-2xl font-extrabold leading-none my-1 {mod_cls}')

                            with ui.row().classes('w-full items-center justify-center gap-1.5 pt-1.5 border-t border-slate-800/90 no-wrap'):
                                if has_save:
                                    ui.label(si).classes(f'{sc} text-xs leading-none')
                                    ui.label(save_label).classes('text-[10px] uppercase tracking-wider text-slate-400')
                                    ui.label(_fmt_bonus(a['save_total'])).classes(
                                        'text-xs font-mono font-bold ' + ('text-white' if prof_active else 'text-slate-300')
                                    )
                                else:
                                    ui.label('No Save').classes('text-[10px] text-slate-600 italic')

            key_map = {"STR": "str_score", "DEX": "dex_score", "CON": "con_score",
                       "INT": "int_score", "WIS": "wis_score", "CHA": "cha_score",
                       "VIG": "vig_score", "TEC": "tec_score", "PEO": "peo_score"}

            with edit_col:
                ui.label("Score Breakdown & Saving Throw Proficiencies").classes('text-xs text-slate-400')
                for a in attrs:
                    key = a['label']
                    has_save = a.get('has_save', True)
                    save_label = a.get('save_label') or ''
                    save_prof_state[key] = [a['save_proficiency']]
                    hdr = f"{key} ({save_label} save)" if (has_save and save_label) else key
                    with ui.column().classes(f'w-full {SHEET_TILE_CLASSES} p-2.5 gap-1.5'):
                        ui.label(hdr).classes('font-bold text-indigo-300 text-xs tracking-wider')
                        with ui.row().classes('w-full gap-1.5 items-end no-wrap'):
                            score_inputs[f"{key}_base"]   = ui.number('Base',  value=a['base'],   min=3, max=24, step=1).classes('flex-1').props('dense outlined dark')
                            score_inputs[f"{key}_racial"] = ui.number('Race',  value=a['racial'], step=1).classes('flex-1').props('dense outlined dark')
                            score_inputs[f"{key}_level"]  = ui.number('ASI',   value=a['level'],  step=1).classes('flex-1').props('dense outlined dark')
                            score_inputs[f"{key}_misc"]   = ui.number('Misc',  value=a['misc'],   step=1).classes('flex-1').props('dense outlined dark')

                            if has_save:
                                si, sc = _PROF_ICONS[save_prof_state[key][0]]
                                save_badge = ui.label(si).classes(f'{sc} w-6 text-center cursor-pointer text-lg ml-1').tooltip('Click to cycle save proficiency')

                                def _make_cycle(badge_el, attr_key):
                                    def _cycle():
                                        save_prof_state[attr_key][0] = (save_prof_state[attr_key][0] + 1) % 4
                                        ni, nc = _PROF_ICONS[save_prof_state[attr_key][0]]
                                        badge_el.text = ni
                                        badge_el.classes(replace=f'{nc} w-6 text-center cursor-pointer text-lg ml-1')
                                        badge_el.update()
                                    return _cycle

                                save_badge.on('click', _make_cycle(save_badge, key))
                                save_misc_inputs[key] = ui.number('Save+', value=a['save_misc'], step=1).classes('w-16').props('dense outlined dark')

                async def _save_abilities():
                    # Iterate the *displayed* attributes (6, or 7 when Vigor is
                    # enabled) — the edit inputs only exist for those.
                    displayed = [a['label'] for a in attrs]
                    save_enabled = {a['label'] for a in attrs if a.get('has_save', True)}
                    score_updates = {}
                    # Preserve saves for attributes not currently shown (e.g. a
                    # dormant VIG save while Vigor is hidden) so an ability edit
                    # never silently drops them.
                    new_saves = [st.model_dump() for st in state["cs"].saving_throws
                                 if st.attribute not in displayed]
                    for label in displayed:
                        field = key_map[label]
                        score_updates[field] = {
                            "base":   int(score_inputs[f"{label}_base"].value   or 10),
                            "racial": int(score_inputs[f"{label}_racial"].value or 0),
                            "level":  int(score_inputs[f"{label}_level"].value  or 0),
                            "misc":   int(score_inputs[f"{label}_misc"].value   or 0),
                        }
                        if label in save_enabled:
                            new_saves.append({
                                "attribute":   label,
                                "proficiency": save_prof_state[label][0],
                                "misc":        int(save_misc_inputs[label].value or 0),
                            })
                    score_updates["saving_throws"] = new_saves
                    await _save(score_updates)

                ui.button("Save", on_click=_save_abilities, color="primary").props('unelevated no-caps').classes('mt-2 w-full rounded-lg')

            edit_col.set_visibility(False)
            edit_btn.on_click(make_toggle_handler(is_editing, display_col, edit_col, edit_btn))

    _section()
    return _section
