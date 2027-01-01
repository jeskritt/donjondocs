from nicegui import ui

from app.ui.components.sheet.helpers import make_toggle_handler
from app.ui.theme import SHEET_CARD_CLASSES


def _render_proficiencies(state, char_id, user, _save):
    @ui.refreshable
    def _section():
        cs = state["cs"]
        prof = cs.proficiency
        is_editing = [False]

        with ui.card().classes(f'w-full flex-1 min-w-[260px] {SHEET_CARD_CLASSES}'):
            with ui.row().classes('w-full items-center justify-between'):
                ui.label("Proficiencies").classes('text-xl font-bold text-white tracking-tight')
                edit_btn = ui.button(icon='edit', color=None).props('flat round dense size=sm').classes('text-slate-400 hover:text-white')

            categories = [
                ("Weapons", prof.weapon), ("Armor", prof.armor), ("Languages", prof.language),
                ("Tools", prof.tool), ("Instruments", prof.instrument), ("Games", prof.game),
            ]
            display_col = ui.column().classes('w-full gap-0')
            edit_col = ui.column().classes('w-full gap-2')
            inputs = {}

            with display_col:
                for cat, items in categories:
                    with ui.row().classes('w-full border-b border-slate-800/80 py-1.5 items-start gap-2'):
                        ui.label(f"{cat}:").classes('text-xs font-medium text-slate-400 w-24 shrink-0 pt-0.5')
                        ui.label(', '.join(items) if items else '—').classes(
                            'text-sm flex-1 ' + ('text-slate-100' if items else 'text-slate-600')
                        )

            with edit_col:
                for cat, items in categories:
                    inputs[cat.lower()] = ui.input(cat, value=', '.join(items)).classes('w-full').props('dense outlined dark')

                async def _save_prof():
                    await _save({"proficiency": {
                        "weapon":     [v.strip() for v in (inputs["weapons"].value or "").split(",") if v.strip()],
                        "armor":      [v.strip() for v in (inputs["armor"].value or "").split(",") if v.strip()],
                        "language":   [v.strip() for v in (inputs["languages"].value or "").split(",") if v.strip()],
                        "tool":       [v.strip() for v in (inputs["tools"].value or "").split(",") if v.strip()],
                        "instrument": [v.strip() for v in (inputs["instruments"].value or "").split(",") if v.strip()],
                        "game":       [v.strip() for v in (inputs["games"].value or "").split(",") if v.strip()],
                    }})

                ui.button("Save", on_click=_save_prof, color="primary").props('unelevated no-caps').classes('mt-2 w-full rounded-lg')

            edit_col.set_visibility(False)
            edit_btn.on_click(make_toggle_handler(is_editing, display_col, edit_col, edit_btn))

    _section()
    return _section
