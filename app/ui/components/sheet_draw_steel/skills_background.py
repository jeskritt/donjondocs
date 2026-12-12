"""
AI Helper Docstring
Purpose: Draw Steel Skills (5 official groups granting +2 on Tests, plus custom skills) and Background card (Culture: Environment/Organization/Upbringing/Languages, Career: Name/Benefit/Inciting Incident, Complication: Name/Benefit/Drawback, Wealth & Renown).
Interactions:
- Consumes `state["vd"]["skills_by_group"]` and `state["vd"]["custom_skills"]` from `DrawSteelBuilder`.
- Persists changes via `character_sheet.py`'s `_save()`.
"""

from __future__ import annotations

from nicegui import ui

from app.ui.theme import DIALOG_CARD_STYLE


def _render_draw_steel_skills_and_background(state, char_id, user, _save):
    """Render the Draw Steel 5-group Skills card and Culture/Career/Complication card."""

    async def _toggle_skill(skill_name: str) -> None:
        cs = state["cs"]
        existing = list(cs.skills or [])
        low_map = {s.strip().lower(): i for i, s in enumerate(existing)}
        key = skill_name.strip().lower()
        if key in low_map:
            existing.pop(low_map[key])
        else:
            existing.append(skill_name.strip())
        await _save({"skills": existing})

    def _open_background_dialog() -> None:
        cs = state["cs"]
        with ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Culture, Career, Complication & Standing").classes("text-lg font-bold text-white")

            with ui.row().classes("w-full gap-2"):
                wealth_in = ui.number("Wealth", value=cs.wealth, min=0, max=99, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                renown_in = ui.number("Renown", value=cs.renown, min=0, max=99, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                lang_in = ui.input(
                    "Languages (comma-separated)",
                    value=", ".join(cs.languages or []),
                ).props("dense outlined dark").classes("flex-[2]")

            ui.label("Culture").classes("text-xs font-bold uppercase text-amber-300 mt-1")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                env_in = ui.input("Environment", value=cs.culture_environment).props("dense outlined dark").classes("flex-1")
                org_in = ui.input("Organization", value=cs.culture_organization).props("dense outlined dark").classes("flex-1")
                upb_in = ui.input("Upbringing", value=cs.culture_upbringing).props("dense outlined dark").classes("flex-1")

            ui.label("Career").classes("text-xs font-bold uppercase text-amber-300 mt-1")
            car_name = ui.input("Career Name", value=cs.career).props("dense outlined dark").classes("w-full")
            car_ben = ui.textarea("Career Benefit", value=cs.career_benefit).props("dense outlined dark autogrow").classes("w-full")
            car_inc = ui.textarea("Inciting Incident", value=cs.career_inciting_incident).props(
                "dense outlined dark autogrow"
            ).classes("w-full")

            ui.label("Complication").classes("text-xs font-bold uppercase text-rose-300 mt-1")
            comp_name = ui.input("Complication Name", value=cs.complication_name).props("dense outlined dark").classes("w-full")
            comp_ben = ui.textarea("Complication Benefit", value=cs.complication_benefit).props(
                "dense outlined dark autogrow"
            ).classes("w-full")
            comp_draw = ui.textarea("Complication Drawback", value=cs.complication_drawback).props(
                "dense outlined dark autogrow"
            ).classes("w-full")

            async def _commit() -> None:
                await _save(
                    {
                        "wealth": max(0, int(wealth_in.value or 0)),
                        "renown": max(0, int(renown_in.value or 0)),
                        "languages": [x.strip() for x in (lang_in.value or "").split(",") if x.strip()],
                        "culture_environment": (env_in.value or "").strip(),
                        "culture_organization": (org_in.value or "").strip(),
                        "culture_upbringing": (upb_in.value or "").strip(),
                        "career": (car_name.value or "").strip(),
                        "career_benefit": (car_ben.value or "").strip(),
                        "career_inciting_incident": (car_inc.value or "").strip(),
                        "complication_name": (comp_name.value or "").strip(),
                        "complication_benefit": (comp_ben.value or "").strip(),
                        "complication_drawback": (comp_draw.value or "").strip(),
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    @ui.refreshable
    def _section():
        vd = state["vd"]
        cs = state["cs"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-2 gap-4 items-start"):
            # --- Skills Card (5 Official Groups) ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.column().classes("gap-0"):
                        ui.label("Skills (+2 on Tests)").classes("text-base font-bold text-white")
                        ui.label(f"{len(cs.skills)} trained skills — click any skill to toggle").classes(
                            "text-xs text-slate-400"
                        )

                for grp in vd["skills_by_group"]:
                    with ui.column().classes("w-full gap-1"):
                        ui.label(grp["group"]).classes(
                            "text-[11px] font-bold uppercase tracking-wider text-amber-300"
                        )
                        with ui.row().classes("w-full gap-1.5 flex-wrap"):
                            for sk in grp["skills"]:
                                prof = sk["proficient"]
                                ui.button(
                                    sk["name"] + (" +2" if prof else ""),
                                    on_click=lambda n=sk["name"]: _toggle_skill(n),
                                    color=None,
                                ).props(
                                    ("unelevated" if prof else "outline") + " dense no-caps size=sm"
                                ).classes(
                                    "bg-emerald-800 hover:bg-emerald-700 text-white text-[11px] px-2"
                                    if prof
                                    else "text-slate-400 border-slate-700 hover:text-white text-[11px] px-2"
                                )

                # Custom skills
                if vd["custom_skills"]:
                    ui.label("Custom Skills").classes("text-[11px] font-bold uppercase tracking-wider text-cyan-300")
                    with ui.row().classes("w-full gap-1.5 flex-wrap"):
                        for csk in vd["custom_skills"]:
                            ui.button(
                                f"{csk} +2 ×",
                                on_click=lambda n=csk: _toggle_skill(n),
                                color=None,
                            ).props("unelevated dense no-caps size=sm").classes(
                                "bg-cyan-800 text-white text-[11px] px-2"
                            )

                with ui.row().classes("w-full gap-2 items-center pt-1"):
                    custom_in = ui.input(placeholder="Add custom skill…").props("dense outlined dark").classes("flex-1")

                    async def _add_custom() -> None:
                        val = (custom_in.value or "").strip()
                        if val:
                            await _toggle_skill(val)
                            custom_in.set_value("")

                    ui.button("Add", icon="add", on_click=_add_custom, color=None).props(
                        "outline dense no-caps size=sm"
                    ).classes("text-slate-200 border-slate-600 px-3")

            # --- Culture, Career, Complication, Standing ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Background, Culture & Complication").classes("text-base font-bold text-white")
                    ui.button(icon="edit", on_click=_open_background_dialog, color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400")

                # Standing & Languages strip
                with ui.row().classes("w-full gap-3 flex-wrap"):
                    with ui.row().classes("items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900/80 border border-slate-800"):
                        ui.label("WEALTH").classes("text-[10px] font-bold text-slate-400")
                        ui.label(str(cs.wealth)).classes("text-base font-bold text-amber-300")
                    with ui.row().classes("items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900/80 border border-slate-800"):
                        ui.label("RENOWN").classes("text-[10px] font-bold text-slate-400")
                        ui.label(str(cs.renown)).classes("text-base font-bold text-emerald-300")
                    with ui.row().classes("items-center gap-1.5 px-3 py-1.5 rounded bg-slate-900/80 border border-slate-800 flex-1"):
                        ui.label("LANGUAGES").classes("text-[10px] font-bold text-slate-400")
                        ui.label(", ".join(cs.languages or ["Caelian"])).classes("text-xs text-slate-200")

                # Culture
                with ui.column().classes("w-full gap-1 p-3 rounded bg-[#141420] border border-slate-800"):
                    ui.label("Culture").classes("text-xs font-bold uppercase text-amber-300")
                    ui.label(
                        f"Environment: {cs.culture_environment or '—'} • "
                        f"Organization: {cs.culture_organization or '—'} • "
                        f"Upbringing: {cs.culture_upbringing or '—'}"
                    ).classes("text-xs text-slate-300")

                # Career
                with ui.column().classes("w-full gap-1 p-3 rounded bg-[#141420] border border-slate-800"):
                    ui.label(f"Career: {cs.career or '—'}").classes("text-xs font-bold uppercase text-amber-300")
                    if cs.career_benefit:
                        ui.label(f"Benefit: {cs.career_benefit}").classes("text-xs text-slate-200")
                    if cs.career_inciting_incident:
                        ui.label(f"Inciting Incident: {cs.career_inciting_incident}").classes("text-xs text-slate-400 italic")

                # Complication
                with ui.column().classes("w-full gap-1 p-3 rounded bg-[#141420] border border-slate-800"):
                    ui.label(f"Complication: {cs.complication_name or 'None'}").classes(
                        "text-xs font-bold uppercase text-rose-300"
                    )
                    if cs.complication_benefit:
                        ui.label(f"Benefit: {cs.complication_benefit}").classes("text-xs text-emerald-200")
                    if cs.complication_drawback:
                        ui.label(f"Drawback: {cs.complication_drawback}").classes("text-xs text-rose-200")

    _section()
    return _section
