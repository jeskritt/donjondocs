from nicegui import ui

from app.ui.async_helpers import defer_load
from app.ui.components.sheet.helpers import make_toggle_handler
from app.ui.theme import SHEET_CARD_CLASSES
from app.schemas.char_sheet_global import SheetStyle
from app.services.session import service_session
from app.services.global_items_service import list_destinies


def _render_description(state, char_id, user, _save):
    @ui.refreshable
    def _section():
        vd = state["vd"]
        cs = state["cs"]
        details = vd.get("details", {})
        is_editing = [False]

        with ui.card().classes(f'w-full flex-1 min-w-[260px] {SHEET_CARD_CLASSES}'):
            with ui.row().classes('w-full items-center justify-between'):
                ui.label("Description").classes('text-xl font-bold text-white tracking-tight')
                edit_btn = ui.button(icon='edit', color=None).props('flat round dense size=sm').classes('text-slate-400 hover:text-white')

            display_col = ui.column().classes('w-full gap-0').style('max-height: 600px; overflow-y: auto;')
            edit_col = ui.column().classes('w-full gap-2').style('max-height: 600px; overflow-y: auto;')

            hide_ideals = bool(details.get("ideals_suppressed"))
            hide_bonds = bool(details.get("bonds_suppressed"))
            hide_flaws = bool(details.get("flaws_suppressed"))
            hide_alignment = bool(details.get("alignment_suppressed"))
            hide_deity = bool(details.get("deity_suppressed"))
            show_cadre_mosaic = bool(details.get("show_cadre_mosaic"))
            show_carbon_details = bool(details.get("show_carbon_details"))

            with display_col:
                rows = [
                    ("Background", cs.background),
                    ("Size", cs.size),
                    ("XP", str(cs.experience_points or "Milestone")),
                ]
                if show_cadre_mosaic:
                    rows.append(("Cadre", details.get("cadre") or "—"))
                    m_score = details.get("mosaic_score", 1)
                    m_life = details.get("mosaic_lifestyle", "")
                    rows.append(("Mosaic Score", f"{m_score} ({m_life})" if m_life else str(m_score)))
                if show_carbon_details:
                    rows.append(("Street Influence", f"{details.get('street_influence', 0)} / 20"))
                    rows.append(("Corporate Influence", f"{details.get('corporate_influence', 0)} / 20"))
                    rows.append(("Vice", details.get("vice") or "—"))
                    if details.get("careers"):
                        rows.append(("Careers", details.get("careers")))
                destiny = details.get("destiny")
                if destiny is not None:
                    rows.append(("Destiny", destiny.get("name", "")))
                for label, val in rows:
                    with ui.row().classes('w-full justify-between border-b border-slate-800/80 py-1.5 gap-2'):
                        ui.label(f"{label}:").classes('text-xs font-medium text-slate-400 shrink-0')
                        ui.label(val).classes('text-slate-100 text-sm text-right flex-1')

                if destiny is not None:
                    destiny_subs = [
                        ("Source of Inspiration", destiny.get("src_inspiration", "")),
                        ("Inspiration Feat", destiny.get("inspiration_feat", "")),
                        ("Fulfillment Feat", destiny.get("fullfillment", "")),
                    ]
                    for label, val in destiny_subs:
                        if not val:
                            continue
                        with ui.row().classes('w-full justify-between border-b border-slate-800/80 py-1.5 pl-4 gap-2'):
                            ui.label(f"{label}:").classes('text-slate-500 text-xs shrink-0')
                            ui.label(val).classes('text-slate-200 text-sm text-right flex-1')

                phys_rows = [
                    ("Title", details.get("title", ""), True),
                    ("Age", details.get("age", ""), True),
                    ("Gender", details.get("gender", ""), True),
                    ("Height", details.get("height", ""), True),
                    ("Weight", details.get("weight", ""), True),
                    ("Eyes", details.get("eyes", ""), True),
                    ("Hair", details.get("hair", ""), True),
                    ("Skin", details.get("skin", ""), True),
                    ("Deity", details.get("deity", ""), not hide_deity),
                    ("Alignment", details.get("alignment", ""), not hide_alignment),
                ]
                for label, val, visible in phys_rows:
                    if not visible or not val:
                        continue
                    with ui.row().classes('w-full justify-between border-b border-slate-800/80 py-1.5 gap-2'):
                        ui.label(f"{label}:").classes('text-xs font-medium text-slate-400 shrink-0')
                        ui.label(val).classes('text-slate-100 text-sm text-right flex-1')

                rp_rows = [
                    ("Appearance", cs.appearance, True),
                    ("Personality", cs.personality, True),
                    ("Ideals", cs.ideals, not hide_ideals),
                    ("Bonds", cs.bonds, not hide_bonds),
                    ("Flaws", cs.flaws, not hide_flaws),
                    ("Backstory", cs.backstory, True),
                ]
                for label, val, visible in rp_rows:
                    if not visible or not val:
                        continue
                    with ui.column().classes('w-full gap-0.5 border-b border-slate-800/80 py-1.5'):
                        ui.label(f"{label}:").classes('text-slate-400 text-xs font-medium')
                        ui.label(val).classes('text-slate-200 text-sm whitespace-pre-wrap')

            with edit_col:
                inp_bg      = ui.input("Background", value=cs.background).classes('w-full').props('dense outlined dark')
                inp_size    = ui.select(["Tiny","Small","Medium","Large","Huge","Gargantuan"], label="Size", value=cs.size).classes('w-full').props('dense outlined dark')
                inp_xp      = ui.number("XP", value=cs.experience_points or 0, step=1, min=0).classes('w-full').props('dense outlined dark')
                inp_cadre = None
                inp_mosaic = None
                if show_cadre_mosaic:
                    with ui.row().classes('w-full gap-2'):
                        inp_cadre = ui.input("Cadre", value=details.get("cadre", "")).classes('flex-[2]').props('dense outlined dark')
                        inp_mosaic = ui.number("Mosaic Score (1-10)", value=details.get("mosaic_score", 1), step=1, min=1, max=10).classes('flex-1').props('dense outlined dark')
                inp_street_inf = None
                inp_corp_inf = None
                inp_vice = None
                inp_careers = None
                if show_carbon_details:
                    with ui.row().classes('w-full gap-2'):
                        inp_street_inf = ui.number("Street Influence (0-20)", value=details.get("street_influence", 0), step=1, min=0, max=20).classes('flex-1').props('dense outlined dark')
                        inp_corp_inf = ui.number("Corporate Influence (0-20)", value=details.get("corporate_influence", 0), step=1, min=0, max=20).classes('flex-1').props('dense outlined dark')
                    inp_vice = ui.input("Vice", value=details.get("vice", "")).classes('w-full').props('dense outlined dark')
                    inp_careers = ui.input("Careers (e.g. Criminal 3 yrs, Technician 2 yrs)", value=details.get("careers", "")).classes('w-full').props('dense outlined dark')
                inp_destiny_name = None
                inp_destiny_src = None
                inp_destiny_feat = None
                inp_destiny_full = None
                if destiny is not None:
                    destiny_options = {}

                    async def _load_destiny_options():
                        async with service_session() as s:
                            rows = await list_destinies(s, SheetStyle(cs.style), user.id)
                        for r in rows:
                            destiny_options[r.name] = {
                                "src_inspiration": r.src_inspiration or "",
                                "inspiration_feat": r.inspiration_feat or "",
                                "fullfillment": r.fullfillment or "",
                            }
                        inp_destiny_name.set_autocomplete(list(destiny_options.keys()))

                    def _on_destiny_select(e):
                        chosen = destiny_options.get(e.value)
                        if chosen:
                            inp_destiny_src.set_value(chosen["src_inspiration"])
                            inp_destiny_feat.set_value(chosen["inspiration_feat"])
                            inp_destiny_full.set_value(chosen["fullfillment"])

                    inp_destiny_name = ui.input(
                        "Destiny", value=cs.destiny.name,
                        on_change=_on_destiny_select,
                    ).classes('w-full').props('dense outlined dark')
                    with ui.row().classes('w-full gap-2 pl-4'):
                        inp_destiny_src = ui.input("Source of Inspiration", value=cs.destiny.src_inspiration).classes('flex-1').props('dense outlined dark')
                        inp_destiny_feat = ui.input("Inspiration Feat", value=cs.destiny.inspiration_feat).classes('flex-1').props('dense outlined dark')
                    with ui.row().classes('w-full pl-4'):
                        inp_destiny_full = ui.input("Fulfillment Feat", value=cs.destiny.fullfillment).classes('flex-1').props('dense outlined dark')

                    defer_load(_load_destiny_options, delay=0.1)

                ui.separator().classes('my-1 bg-slate-800')
                ui.label("Physical Description").classes('text-slate-400 text-[11px] font-semibold uppercase tracking-wider')
                inp_title   = ui.input("Title", value=details.get("title", "")).classes('w-full').props('dense outlined dark')
                with ui.row().classes('w-full gap-2'):
                    inp_age     = ui.input("Age", value=details.get("age", "")).classes('flex-1').props('dense outlined dark')
                    inp_gender  = ui.input("Gender", value=details.get("gender", "")).classes('flex-1').props('dense outlined dark')
                with ui.row().classes('w-full gap-2'):
                    inp_height = ui.input("Height", value=details.get("height", "")).classes('flex-1').props('dense outlined dark')
                    inp_weight = ui.input("Weight", value=details.get("weight", "")).classes('flex-1').props('dense outlined dark')
                with ui.row().classes('w-full gap-2'):
                    inp_eyes = ui.input("Eyes", value=details.get("eyes", "")).classes('flex-1').props('dense outlined dark')
                    inp_hair = ui.input("Hair", value=details.get("hair", "")).classes('flex-1').props('dense outlined dark')
                    inp_skin = ui.input("Skin", value=details.get("skin", "")).classes('flex-1').props('dense outlined dark')
                inp_deity   = None if hide_deity else ui.input("Deity", value=details.get("deity", "")).classes('w-full').props('dense outlined dark')
                inp_align   = None if hide_alignment else ui.input("Alignment", value=details.get("alignment", "")).classes('w-full').props('dense outlined dark')

                ui.separator().classes('my-1 bg-slate-800')
                ui.label("Roleplaying").classes('text-slate-400 text-[11px] font-semibold uppercase tracking-wider')
                inp_appear = ui.textarea("Appearance", value=cs.appearance).classes('w-full').props('dense outlined dark rows=2')
                inp_pers   = ui.textarea("Personality", value=cs.personality).classes('w-full').props('dense outlined dark rows=2')
                inp_ideals = None if hide_ideals else ui.textarea("Ideals", value=cs.ideals).classes('w-full').props('dense outlined dark rows=2')
                inp_bonds  = None if hide_bonds  else ui.textarea("Bonds", value=cs.bonds).classes('w-full').props('dense outlined dark rows=2')
                inp_flaws  = None if hide_flaws  else ui.textarea("Flaws", value=cs.flaws).classes('w-full').props('dense outlined dark rows=2')
                inp_back   = ui.textarea("Backstory", value=cs.backstory).classes('w-full').props('dense outlined dark rows=4')

                async def _save_desc():
                    updates = {
                        "background": inp_bg.value or "Peasant",
                        "size": inp_size.value or "Medium",
                        "experience_points": int(inp_xp.value or 0),
                        "appearance": inp_appear.value or "",
                        "personality": inp_pers.value or "",
                        "backstory": inp_back.value or "",
                        "title": inp_title.value or "",
                        "age": inp_age.value or "",
                        "gender": inp_gender.value or "",
                        "height": inp_height.value or "",
                        "weight": inp_weight.value or "",
                        "eyes": inp_eyes.value or "",
                        "hair": inp_hair.value or "",
                        "skin": inp_skin.value or "",
                        "deity": (inp_deity.value or "") if inp_deity is not None else details.get("deity", ""),
                    }
                    if inp_cadre  is not None: updates["cadre"] = (inp_cadre.value or "").strip()
                    if inp_mosaic is not None: updates["mosaic_score"] = max(1, min(10, int(inp_mosaic.value or 1)))
                    if inp_street_inf is not None: updates["street_influence"] = max(0, min(20, int(inp_street_inf.value or 0)))
                    if inp_corp_inf is not None: updates["corporate_influence"] = max(0, min(20, int(inp_corp_inf.value or 0)))
                    if inp_vice is not None: updates["vice"] = (inp_vice.value or "").strip()
                    if inp_careers is not None: updates["careers"] = (inp_careers.value or "").strip()
                    if inp_ideals is not None: updates["ideals"] = inp_ideals.value or ""
                    if inp_bonds  is not None: updates["bonds"]  = inp_bonds.value or ""
                    if inp_flaws  is not None: updates["flaws"]  = inp_flaws.value or ""
                    if inp_align  is not None: updates["alignment"] = inp_align.value or ""
                    if inp_destiny_name is not None:
                        updates["destiny"] = {
                            "name": inp_destiny_name.value or "",
                            "src_inspiration": inp_destiny_src.value or "",
                            "inspiration_feat": inp_destiny_feat.value or "",
                            "fullfillment": inp_destiny_full.value or "",
                        }
                    await _save(updates)

                ui.button("Save", on_click=_save_desc, color="primary").props('unelevated no-caps').classes('mt-2 w-full rounded-lg')

            edit_col.set_visibility(False)
            edit_btn.on_click(make_toggle_handler(is_editing, display_col, edit_col, edit_btn))

    _section()
    return _section
