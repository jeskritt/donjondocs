"""
AI Helper Docstring
Purpose: Draw Steel Skills (5 official groups granting +2 on Tests, plus custom skills) and Background card (Culture: Environment/Organization/Upbringing/Languages, Career: Name/Benefit/Inciting Incident, Complication: Name/Benefit/Drawback, Wealth & Renown).
Interactions:
- Consumes `state["vd"]["skills_by_group"]` and `state["vd"]["custom_skills"]` from `DrawSteelBuilder`.
- Persists changes via `character_sheet.py`'s `_save()`.
"""

from __future__ import annotations

from nicegui import context as nicegui_context, ui

from app.schemas.draw_steel import DRAW_STEEL_SKILL_GROUPS
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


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

    async def _save_skill_note(skill_name: str, note: str) -> None:
        cs = state["cs"]
        notes = dict(cs.skill_notes or {})
        target = skill_name.strip()
        # Replace any case-insensitive existing key cleanly
        for k in list(notes.keys()):
            if k.strip().lower() == target.lower():
                del notes[k]
        cleaned = note.strip()
        if cleaned and target:
            notes[target] = cleaned
        await _save({"skill_notes": notes})

    def _open_skill_notes_dialog(initial_skill: str | None = None) -> None:
        cs = state["cs"]
        vd = state["vd"]
        trained_lower = {s.strip().lower() for s in (cs.skills or []) if s.strip()}
        all_canonical = [
            sk for group_list in DRAW_STEEL_SKILL_GROUPS.values() for sk in group_list
        ]
        all_names = list(dict.fromkeys(all_canonical + list(vd.get("custom_skills") or [])))
        # Sort trained skills first so annotating a trained skill like Alertness is effortless
        sorted_names = sorted(
            all_names,
            key=lambda n: (0 if n.lower() in trained_lower else 1, n.lower()),
        )
        skill_options = {
            n: (f"★ {n} (+2)" if n.lower() in trained_lower else n)
            for n in sorted_names
        }
        default_skill = (
            initial_skill
            if initial_skill and initial_skill in skill_options
            else (sorted_names[0] if sorted_names else "")
        )
        notes_map = vd.get("skill_notes_map") or {}
        init_note = notes_map.get(default_skill.lower(), "") if default_skill else ""

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-lg max-h-[85vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Skill Annotations & Edges").classes("text-lg font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            ui.label(
                "Annotate any skill with perk edges, banes, or situational bonuses (e.g. Danger Sense → Edge in natural environments)."
            ).classes("text-xs text-slate-400")

            skill_sel = ui.select(
                options=skill_options,
                value=default_skill,
                label="Skill",
                with_input=True,
                new_value_mode="add-unique",
            ).props("dense outlined dark").classes("w-full")

            note_in = ui.input(
                "Annotation / Note (leave blank to clear)",
                value=init_note,
                placeholder="e.g. Edge in natural environments (Danger Sense)",
            ).props("dense outlined dark clearable").classes("w-full")

            def _on_pick_skill(e) -> None:
                picked = str(e.value or "").strip()
                live_notes = (state["vd"].get("skill_notes_map") or {})
                note_in.set_value(live_notes.get(picked.lower(), ""))

            skill_sel.on_value_change(_on_pick_skill)

            async def _commit_note() -> None:
                sk = str(skill_sel.value or "").strip()
                if not sk:
                    notify_error("Please select a skill.")
                    return
                await _save_skill_note(sk, str(note_in.value or ""))
                _existing_list.refresh()
                if initial_skill:
                    dlg.close()

            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Save Note", icon="save", on_click=_commit_note, color=None).props(
                    "unelevated dense no-caps"
                ).classes("bg-amber-700 hover:bg-amber-600 text-white px-3")

            @ui.refreshable
            def _existing_list():
                ann = state["vd"].get("annotated_skills") or []
                if not ann:
                    ui.label("No skill annotations yet.").classes("text-xs text-slate-500 italic pt-1")
                    return
                ui.separator().classes("bg-slate-800")
                ui.label("Current Skill Notes").classes("text-xs font-bold uppercase text-amber-300")
                for item in ann:
                    with ui.row().classes(
                        "w-full items-center justify-between gap-2 px-2 py-1.5 rounded bg-slate-900/80 border border-slate-800"
                    ):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            with ui.row().classes("items-center gap-1.5"):
                                ui.label(item["name"]).classes("text-xs font-bold text-white")
                                if item["proficient"]:
                                    ui.badge("+2", color="green-9").classes("text-[9px]")
                            ui.label(item["note"]).classes("text-xs text-amber-200/90 italic")
                        with ui.row().classes("items-center gap-0.5 shrink-0"):
                            def _load_for_edit(n=item["name"], nt=item["note"]):
                                if n not in skill_options:
                                    skill_options[n] = n
                                    skill_sel.set_options(skill_options)
                                skill_sel.set_value(n)
                                note_in.set_value(nt)

                            ui.button(icon="edit", on_click=_load_for_edit, color=None).props(
                                "flat round dense size=xs"
                            ).classes("text-slate-400")

                            async def _del_note(n=item["name"]):
                                await _save_skill_note(n, "")
                                if str(skill_sel.value or "").strip().lower() == n.lower():
                                    note_in.set_value("")
                                _existing_list.refresh()

                            ui.button(icon="delete_outline", on_click=_del_note, color=None).props(
                                "flat round dense size=xs"
                            ).classes("text-slate-500 hover:text-red-400")

            _existing_list()

            with ui.row().classes("w-full justify-end mt-2"):
                ui.button("Done", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")
        dlg.open()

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
                with ui.row().classes("w-full items-center justify-between gap-2"):
                    with ui.column().classes("gap-0"):
                        ui.label("Skills (+2 on Tests)").classes("text-base font-bold text-white")
                        ui.label(f"{len(cs.skills)} trained skills — click any skill to toggle").classes(
                            "text-xs text-slate-400"
                        )
                    ui.button(
                        "Annotate",
                        icon="edit_note",
                        on_click=lambda: _open_skill_notes_dialog(None),
                        color=None,
                    ).props("outline dense no-caps size=sm").classes(
                        "text-amber-200 border-amber-800/70 px-2.5"
                    ).tooltip("Add or edit skill notes & perk edges (like 5e skill notes)")

                for grp in vd["skills_by_group"]:
                    with ui.column().classes("w-full gap-1"):
                        ui.label(grp["group"]).classes(
                            "text-[11px] font-bold uppercase tracking-wider text-amber-300"
                        )
                        with ui.row().classes("w-full gap-1.5 flex-wrap"):
                            for sk in grp["skills"]:
                                prof = sk["proficient"]
                                note = sk.get("note") or ""
                                lbl = sk["name"] + (" +2" if prof else "") + (" ★" if note else "")
                                btn_cls = (
                                    "bg-emerald-800 hover:bg-emerald-700 text-white text-[11px] px-2"
                                    + (" border border-amber-400/80" if note else "")
                                    if prof
                                    else (
                                        "text-amber-200 border-amber-700/80 hover:text-white text-[11px] px-2"
                                        if note
                                        else "text-slate-400 border-slate-700 hover:text-white text-[11px] px-2"
                                    )
                                )
                                sk_btn = ui.button(
                                    lbl,
                                    on_click=lambda n=sk["name"]: _toggle_skill(n),
                                    color=None,
                                ).props(
                                    ("unelevated" if prof else "outline") + " dense no-caps size=sm"
                                ).classes(btn_cls)
                                if note:
                                    sk_btn.tooltip(note)

                # Custom skills
                if vd["custom_skills"]:
                    notes_map = vd.get("skill_notes_map") or {}
                    ui.label("Custom Skills").classes("text-[11px] font-bold uppercase tracking-wider text-cyan-300")
                    with ui.row().classes("w-full gap-1.5 flex-wrap"):
                        for csk in vd["custom_skills"]:
                            cnote = notes_map.get(csk.lower(), "")
                            cbtn = ui.button(
                                f"{csk} +2" + (" ★" if cnote else "") + " ×",
                                on_click=lambda n=csk: _toggle_skill(n),
                                color=None,
                            ).props("unelevated dense no-caps size=sm").classes(
                                "bg-cyan-800 text-white text-[11px] px-2"
                                + (" border border-amber-400/80" if cnote else "")
                            )
                            if cnote:
                                cbtn.tooltip(cnote)

                # Active Skill Annotations / Edges list (always visible at a glance!)
                annotated = vd.get("annotated_skills") or []
                if annotated:
                    with ui.column().classes(
                        "w-full gap-1.5 p-2.5 rounded-lg bg-[#141420] border border-amber-900/50"
                    ):
                        ui.label("Skill Notes & Edges").classes(
                            "text-[11px] font-bold uppercase tracking-wider text-amber-300"
                        )
                        for item in annotated:
                            with ui.row().classes("w-full items-start justify-between gap-2"):
                                with ui.row().classes("items-baseline gap-1.5 flex-wrap flex-1 min-w-0"):
                                    ui.label(item["name"]).classes("text-xs font-bold text-white")
                                    if item["proficient"]:
                                        ui.badge("+2", color="green-9").classes("text-[9px]")
                                    ui.label(f"— {item['note']}").classes("text-xs text-amber-200/90 italic")
                                with ui.row().classes("items-center gap-0.5 shrink-0"):
                                    ui.button(
                                        icon="edit",
                                        on_click=lambda n=item["name"]: _open_skill_notes_dialog(n),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white")
                                    ui.button(
                                        icon="close",
                                        on_click=lambda n=item["name"]: _save_skill_note(n, ""),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-500 hover:text-red-400")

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
                with ui.column().classes("w-full gap-1.5 p-3 rounded bg-[#141420] border border-slate-800"):
                    ui.label(f"Career: {cs.career or '—'}").classes("text-xs font-bold uppercase text-amber-300")
                    if cs.career_benefit:
                        with ui.column().classes("w-full gap-0.5"):
                            ui.label("Benefit").classes("text-[10px] font-bold uppercase tracking-wider text-slate-400")
                            render_plain_markdown(
                                cs.career_benefit,
                                classes="w-full text-xs text-slate-200 leading-relaxed whitespace-normal",
                            )
                    if cs.career_inciting_incident:
                        with ui.column().classes("w-full gap-0.5"):
                            ui.label("Inciting Incident").classes("text-[10px] font-bold uppercase tracking-wider text-slate-400")
                            render_plain_markdown(
                                cs.career_inciting_incident,
                                classes="w-full text-xs text-slate-300 italic leading-relaxed whitespace-normal",
                            )

                # Complication
                with ui.column().classes("w-full gap-1.5 p-3 rounded bg-[#141420] border border-slate-800"):
                    ui.label(f"Complication: {cs.complication_name or 'None'}").classes(
                        "text-xs font-bold uppercase text-rose-300"
                    )
                    if cs.complication_benefit:
                        with ui.column().classes("w-full gap-0.5"):
                            ui.label("Benefit").classes("text-[10px] font-bold uppercase tracking-wider text-emerald-400/90")
                            render_plain_markdown(
                                cs.complication_benefit,
                                classes="w-full text-xs text-emerald-200 leading-relaxed whitespace-normal",
                            )
                    if cs.complication_drawback:
                        with ui.column().classes("w-full gap-0.5"):
                            ui.label("Drawback").classes("text-[10px] font-bold uppercase tracking-wider text-rose-400/90")
                            render_plain_markdown(
                                cs.complication_drawback,
                                classes="w-full text-xs text-rose-200 leading-relaxed whitespace-normal",
                            )

    _section()
    return _section
