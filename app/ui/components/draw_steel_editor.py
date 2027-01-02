"""
AI Helper Docstring
Purpose: Create / Edit Identity modal for Draw Steel heroes (`open_draw_steel_character_editor`). Lets players choose Name, Class (all 11 seeded classes + custom), Subclass, Ancestry (all 12 core + custom), Level (1-10), Career, optional Heroic Resource override, and (on creation) an optional starting Kit from the catalog.
Interactions:
- `app.schemas.draw_steel`: `DRAW_STEEL_CLASS_DEFAULTS`, `DRAW_STEEL_ANCESTRY_DEFAULTS`.
- Called by `app/ui/pages/sheet_creator.py` and `app/ui/components/sheet_draw_steel/top_bar.py`.
"""

from __future__ import annotations

import asyncio

from nicegui import ui

from app.schemas.draw_steel import DRAW_STEEL_ANCESTRY_DEFAULTS, DRAW_STEEL_CLASS_DEFAULTS
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


async def open_draw_steel_character_editor(
    *,
    available_kits: list[str] | None = None,
    initial: dict | None = None,
    title: str = "New Draw Steel Hero",
    confirm_label: str = "Create",
) -> dict | None:
    """Open the Draw Steel Hero Create/Edit dialog and return form dict or None on cancel."""
    is_create = initial is None
    init = initial or {}

    class_names = sorted(DRAW_STEEL_CLASS_DEFAULTS.keys())
    ancestry_names = sorted(DRAW_STEEL_ANCESTRY_DEFAULTS.keys())
    kit_options = ["(None / Choose Later)"] + sorted(available_kits or [])

    result_future: asyncio.Future[dict | None] = asyncio.get_running_loop().create_future()

    def _finish(val: dict | None) -> None:
        if not result_future.done():
            result_future.set_result(val)
        dlg.close()

    with ui.dialog() as dlg, ui.card().classes("w-full max-w-lg p-5 gap-3").style(DIALOG_CARD_STYLE):
        ui.label(title).classes("text-xl font-bold text-white")

        name_in = ui.input(
            "Hero Name *",
            value=str(init.get("name") or ""),
            placeholder="e.g. Ser Kaelen of Vasloria",
        ).props("dense outlined dark").classes("w-full")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            cls_in = ui.select(
                options=class_names,
                value=str(init.get("hero_class") or "Censor"),
                label="Class",
                with_input=True,
                new_value_mode="add-unique",
            ).props("dense outlined dark").classes("flex-1 min-w-[160px]")

            subclass_in = ui.input(
                "Subclass (optional)",
                value=str(init.get("subclass") or ""),
                placeholder="e.g. Exorcist, Berserker, Vanguard…",
            ).props("dense outlined dark").classes("flex-1 min-w-[160px]")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            anc_in = ui.select(
                options=ancestry_names,
                value=str(init.get("ancestry") or "Human"),
                label="Ancestry",
                with_input=True,
                new_value_mode="add-unique",
            ).props("dense outlined dark").classes("flex-1 min-w-[150px]")

            lvl_in = ui.number(
                "Level (1–10)",
                value=int(init.get("level") or 1),
                min=1,
                max=10,
                step=1,
            ).props("dense outlined dark").classes("w-28")

            xp_in = ui.number(
                "XP",
                value=int(init.get("xp") or 0),
                min=0,
                max=9999,
                step=1,
            ).props("dense outlined dark").classes("w-24")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            career_in = ui.input(
                "Career (optional)",
                value=str(init.get("career") or ""),
                placeholder="e.g. Soldier, Sage, Artisan, Criminal…",
            ).props("dense outlined dark").classes("flex-1 min-w-[160px]")

            res_default = str(
                init.get("heroic_resource_name")
                or DRAW_STEEL_CLASS_DEFAULTS.get(str(cls_in.value), {}).get("heroic_resource", "Wrath")
            )
            res_in = ui.input(
                "Heroic Resource",
                value=res_default,
            ).props("dense outlined dark").classes("w-40")

        kit_sel = None
        kit2_sel = None
        if is_create and available_kits:
            kit_sel = ui.select(
                options=kit_options,
                value="(None / Choose Later)",
                label="Starting Kit (auto-fills bonuses & pins Signature Ability)",
                with_input=True,
            ).props("dense outlined dark").classes("w-full")

            kit2_sel = ui.select(
                options=kit_options,
                value="(None / Choose Later)",
                label="2nd Starting Kit (Tactician Field Arsenal)",
                with_input=True,
            ).props("dense outlined dark").classes("w-full")
            kit2_sel.set_visibility(str(cls_in.value or "").strip().lower() == "tactician")

        def _on_class_change(e) -> None:
            cls_name = str(e.value or "")
            info = DRAW_STEEL_CLASS_DEFAULTS.get(cls_name)
            if info:
                res_in.set_value(str(info["heroic_resource"]))
            if kit2_sel is not None:
                is_tact = cls_name.strip().lower() == "tactician"
                kit2_sel.set_visibility(is_tact)
                if not is_tact:
                    kit2_sel.set_value("(None / Choose Later)")

        cls_in.on_value_change(_on_class_change)

        def _confirm() -> None:
            name = (name_in.value or "").strip()
            if not name:
                notify_error("Please enter a Hero Name.")
                return
            chosen_kit = None
            if kit_sel is not None and kit_sel.value and kit_sel.value != "(None / Choose Later)":
                chosen_kit = str(kit_sel.value)
            chosen_kit2 = None
            if kit2_sel is not None and kit2_sel.value and kit2_sel.value != "(None / Choose Later)":
                chosen_kit2 = str(kit2_sel.value)
            _finish(
                {
                    "name": name,
                    "hero_class": str(cls_in.value or "Censor").strip(),
                    "subclass": (subclass_in.value or "").strip(),
                    "ancestry": str(anc_in.value or "Human").strip(),
                    "level": max(1, min(10, int(lvl_in.value or 1))),
                    "xp": max(0, int(xp_in.value or 0)),
                    "career": (career_in.value or "").strip(),
                    "heroic_resource_name": (res_in.value or "Wrath").strip(),
                    "kit_name": chosen_kit,
                    "second_kit_name": chosen_kit2,
                }
            )

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=lambda: _finish(None), color=None).props("flat no-caps").classes(
                "text-slate-400"
            )
            ui.button(confirm_label, on_click=_confirm, color=None).props("unelevated no-caps").classes(
                "bg-rose-600 hover:bg-rose-500 text-white px-4"
            )

    dlg.on("hide", lambda: _finish(None) if not result_future.done() else None)
    dlg.open()
    return await result_future
