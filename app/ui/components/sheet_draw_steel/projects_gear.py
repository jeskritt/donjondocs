"""
AI Helper Docstring
Purpose: Draw Steel Downtime Projects card (inline progress bars + `+1/+5/+10` point adjusters) and Adventuring Gear / Biography Markdown card, plus the Draw Steel Creator License footer scoped strictly to Draw Steel character sheets.
Interactions:
- `app.schemas.card_systems.DRAW_STEEL_CREATOR_LICENSE_FOOTER`: legal attribution footer.
- `app.ui.components.sheet.helpers.render_plain_markdown`: nh3-sanitized Markdown rendering.
"""

from __future__ import annotations

import uuid

from nicegui import ui

from app.schemas.card_systems import DRAW_STEEL_CREATOR_LICENSE_FOOTER
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


def _render_draw_steel_projects_and_gear(state, char_id, user, _save):
    """Render Downtime Projects, Gear/Bio Markdown, and the Draw Steel Creator License footer."""

    def _open_project_dialog(existing_id: str | None = None) -> None:
        cs = state["cs"]
        existing = next((p for p in cs.projects if p.id == existing_id), None) if existing_id else None
        is_edit = existing is not None

        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("Edit Project" if is_edit else "New Downtime Project").classes("text-lg font-bold text-white")
            name_in = ui.input("Project Name *", value=(existing.name if existing else "")).props(
                "dense outlined dark"
            ).classes("w-full")
            char_in = ui.input(
                "Assigned Characteristic / Roll",
                value=(existing.characteristic if existing else "Reason"),
                placeholder="e.g. Reason or Intuition (Alchemy)",
            ).props("dense outlined dark").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                cur_in = ui.number("Current Points", value=(existing.points_current if existing else 0), min=0, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                goal_in = ui.number("Goal Points", value=(existing.points_goal if existing else 45), min=1, step=5).props(
                    "dense outlined dark"
                ).classes("flex-1")
            notes_in = ui.textarea("Notes", value=(existing.notes if existing else "")).props(
                "dense outlined dark autogrow"
            ).classes("w-full")

            async def _commit() -> None:
                title = (name_in.value or "").strip()
                if not title:
                    notify_error("Project name is required.")
                    return
                entry = {
                    "id": existing.id if existing else str(uuid.uuid4()),
                    "name": title,
                    "characteristic": (char_in.value or "Reason").strip(),
                    "points_current": max(0, int(cur_in.value or 0)),
                    "points_goal": max(1, int(goal_in.value or 45)),
                    "notes": (notes_in.value or "").strip(),
                }
                projs = [p.model_dump() for p in state["cs"].projects]
                if is_edit:
                    projs = [entry if p["id"] == existing.id else p for p in projs]
                else:
                    projs.append(entry)
                await _save({"projects": projs})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    async def _bump_project(proj_id: str, delta: int) -> None:
        projs = [p.model_dump() for p in state["cs"].projects]
        for p in projs:
            if p["id"] == proj_id:
                p["points_current"] = max(0, int(p.get("points_current", 0)) + delta)
        await _save({"projects": projs})

    async def _delete_project(proj_id: str) -> None:
        projs = [p.model_dump() for p in state["cs"].projects if p.id != proj_id]
        await _save({"projects": projs})

    def _open_notes_dialog() -> None:
        cs = state["cs"]
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-2xl p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("Edit Adventuring Gear & Biography").classes("text-lg font-bold text-white")
            gear_in = ui.textarea("Adventuring Gear (Markdown)", value=cs.gear_notes_md).props(
                "dense outlined dark autogrow"
            ).classes("w-full")
            bio_in = ui.textarea("Biography & Connections (Markdown)", value=cs.biography_md).props(
                "dense outlined dark autogrow"
            ).classes("w-full")

            async def _commit() -> None:
                await _save(
                    {
                        "gear_notes_md": (gear_in.value or "").strip(),
                        "biography_md": (bio_in.value or "").strip(),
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
        cs = state["cs"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-2 gap-4 items-start"):
            # --- Downtime Projects ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Downtime Projects").classes("text-base font-bold text-white")
                    ui.button("Add Project", icon="add", on_click=lambda: _open_project_dialog(None), color=None).props(
                        "outline dense no-caps size=sm"
                    ).classes("text-slate-200 border-slate-600 px-2.5")

                if not cs.projects:
                    ui.label("Track crafting, research, and respite projects here.").classes("text-xs text-slate-400")
                else:
                    for proj in cs.projects:
                        ratio = min(1.0, proj.points_current / max(1, proj.points_goal))
                        done = proj.points_current >= proj.points_goal
                        with ui.card().classes("w-full p-3 gap-1.5 bg-[#141420] border border-slate-700/70"):
                            with ui.row().classes("w-full items-center justify-between gap-2"):
                                with ui.column().classes("gap-0"):
                                    with ui.row().classes("items-center gap-2"):
                                        ui.label(proj.name).classes("text-sm font-bold text-white")
                                        if done:
                                            ui.badge("Complete", color="emerald-8").classes("text-[9px]")
                                    ui.label(f"Roll: {proj.characteristic}").classes("text-[11px] text-slate-400")
                                with ui.row().classes("items-center gap-1"):
                                    ui.label(f"{proj.points_current} / {proj.points_goal}").classes(
                                        "text-xs font-bold text-amber-300 mr-1"
                                    )
                                    for step in (1, 5, 10):
                                        ui.button(
                                            f"+{step}",
                                            on_click=lambda pid=proj.id, s=step: _bump_project(pid, s),
                                            color=None,
                                        ).props("outline dense no-caps size=xs").classes(
                                            "text-emerald-300 border-emerald-800/70 px-1.5"
                                        )
                                    ui.button(
                                        icon="edit",
                                        on_click=lambda pid=proj.id: _open_project_dialog(pid),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-400")
                                    ui.button(
                                        icon="delete_outline",
                                        on_click=lambda pid=proj.id: _delete_project(pid),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-500 hover:text-red-400")

                            ui.linear_progress(
                                value=ratio,
                                show_value=False,
                                color="positive" if done else "amber",
                            ).classes("w-full rounded")
                            if proj.notes:
                                ui.label(proj.notes).classes("text-xs text-slate-400")

            # --- Gear & Biography ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Adventuring Gear & Biography").classes("text-base font-bold text-white")
                    ui.button(icon="edit", on_click=_open_notes_dialog, color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400")

                ui.label("Adventuring Gear").classes("text-xs font-bold uppercase text-amber-300")
                if cs.gear_notes_md:
                    with ui.element("div").classes("text-xs text-slate-200"):
                        render_plain_markdown(cs.gear_notes_md)
                else:
                    ui.label("No gear notes yet. Track magic treasures & consumables as cards in the Cards tab!").classes(
                        "text-xs text-slate-500 italic"
                    )

                ui.separator().classes("my-1 bg-slate-800")
                ui.label("Biography & Connections").classes("text-xs font-bold uppercase text-amber-300")
                if cs.biography_md:
                    with ui.element("div").classes("text-xs text-slate-200"):
                        render_plain_markdown(cs.biography_md)
                else:
                    ui.label("No biography recorded yet.").classes("text-xs text-slate-500 italic")

        # Draw Steel Creator License footer — rendered ONLY on Draw Steel character sheets
        ui.label(DRAW_STEEL_CREATOR_LICENSE_FOOTER).classes(
            "w-full text-center text-[11px] text-slate-500 pt-2 pb-4"
        )

    _section()
    return _section
