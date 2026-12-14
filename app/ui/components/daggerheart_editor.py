"""
AI Helper Docstring
Purpose: Create / Edit Identity modal (`open_daggerheart_character_editor`) for Daggerheart (Core + Hope & Fear) characters. Lets players select from all 13 classes (9 Core + 4 Hope & Fear) with live Domain/Evasion/HP preview, auto-filtered Subclasses, 24 Ancestries (+ optional Mixed Ancestry), 15 Communities, optional Hope & Fear Transformation, Pronouns, Level (1-10), and optional Multiclassing (Level 5+).
Interactions:
- `app.schemas.daggerheart`: `DAGGERHEART_CLASS_DEFAULTS`, `DAGGERHEART_ANCESTRIES`, `DAGGERHEART_COMMUNITIES`, `DAGGERHEART_TRANSFORMATIONS`, `DAGGERHEART_DOMAINS`.
- Called by `app/ui/pages/sheet_creator.py` and `app/ui/components/sheet_daggerheart/top_bar.py`.
"""

from __future__ import annotations

import asyncio
from typing import Any

from nicegui import context as nicegui_context, ui

from app.schemas.daggerheart import (
    DAGGERHEART_ANCESTRIES,
    DAGGERHEART_CLASS_DEFAULTS,
    DAGGERHEART_COMMUNITIES,
    DAGGERHEART_DOMAINS,
    DAGGERHEART_TRANSFORMATIONS,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


async def open_daggerheart_character_editor(
    *,
    initial: dict[str, Any] | None = None,
    title: str = "New Daggerheart Character",
    confirm_label: str = "Create",
) -> dict[str, Any] | None:
    """Open the Daggerheart character create/edit modal and resolve with the form dict (or None on cancel)."""
    init = dict(initial or {})
    is_edit = bool(initial)

    class_names = list(DAGGERHEART_CLASS_DEFAULTS.keys())
    init_class = str(init.get("hero_class") or "Bard")
    cls_info = DAGGERHEART_CLASS_DEFAULTS.get(init_class, DAGGERHEART_CLASS_DEFAULTS["Bard"])
    init_subs = list(cls_info.get("subclasses") or [])
    init_sub = str(init.get("subclass") or (init_subs[0] if init_subs else ""))
    init_anc = str(init.get("ancestry") or "Human")
    init_mixed = str(init.get("mixed_ancestry") or "")
    init_comm = str(init.get("community") or "Wanderborne")
    init_trans = str(init.get("transformation") or "")
    init_level = int(init.get("level") or 1)

    fut: asyncio.Future[dict[str, Any] | None] = asyncio.get_running_loop().create_future()

    def _finish(val: dict[str, Any] | None) -> None:
        if not fut.done():
            fut.set_result(val)

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-2xl max-h-[90vh] overflow-y-auto p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(title).classes("text-lg font-bold text-white")
            ui.button(icon="close", on_click=lambda: (_finish(None), dlg.close()), color=None).props(
                "flat round dense"
            ).classes("text-slate-400")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            name_in = ui.input(
                "Character Name *",
                value=str(init.get("name") or ""),
                placeholder="e.g. Vespera Ashveil, Marlowe, Kaelen…",
            ).props("dense outlined dark").classes("flex-[2] min-w-[200px]")
            pronouns_in = ui.input(
                "Pronouns",
                value=str(init.get("pronouns") or ""),
                placeholder="e.g. she/her, they/them",
            ).props("dense outlined dark").classes("flex-1 min-w-[130px]")
            lvl_in = ui.number(
                "Level",
                value=init_level,
                min=1,
                max=10,
                step=1,
            ).props("dense outlined dark").classes("w-24")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            cls_sel = ui.select(
                options=class_names,
                value=init_class if init_class in class_names else class_names[0],
                label="Class (Core + Hope & Fear)",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[170px]")
            sub_sel = ui.select(
                options=init_subs,
                value=init_sub,
                label="Subclass",
                new_value_mode="add-unique",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[170px]")

        preview_lbl = ui.label("").classes(
            "text-xs text-purple-200 bg-purple-950/40 border border-purple-800/60 rounded px-2.5 py-1.5 w-full"
        )

        def _update_class_preview(reset_subclass: bool = False) -> None:
            cname = str(cls_sel.value or "Bard")
            info = DAGGERHEART_CLASS_DEFAULTS.get(cname, DAGGERHEART_CLASS_DEFAULTS["Bard"])
            subs = list(info.get("subclasses") or [])
            if reset_subclass:
                sub_sel.set_options(subs, value=(subs[0] if subs else ""))
            else:
                cur_val = str(sub_sel.value or "")
                opts = list(subs)
                if cur_val and cur_val not in opts:
                    opts.append(cur_val)
                sub_sel.set_options(opts, value=cur_val or (subs[0] if subs else ""))
            doms = " & ".join(info.get("domains") or ())
            exp = info.get("expansion", "Core")
            ev = info.get("starting_evasion", 10)
            hp = info.get("starting_hp", 6)
            hope_feat = info.get("hope_feature_name", "")
            preview_lbl.set_text(
                f"{cname} ({exp}) • Domains: {doms} • Base Evasion {ev} • Starting HP {hp} • Hope Feature: {hope_feat}"
            )

        _update_class_preview(reset_subclass=False)
        cls_sel.on_value_change(lambda _: _update_class_preview(reset_subclass=True))

        with ui.row().classes("w-full gap-2 flex-wrap"):
            anc_sel = ui.select(
                options=list(DAGGERHEART_ANCESTRIES),
                value=init_anc,
                label="Ancestry",
                new_value_mode="add-unique",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[150px]")
            mixed_sel = ui.select(
                options=[""] + list(DAGGERHEART_ANCESTRIES),
                value=init_mixed,
                label="Mixed Ancestry (optional)",
                new_value_mode="add-unique",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[150px]")

        with ui.row().classes("w-full gap-2 flex-wrap"):
            comm_sel = ui.select(
                options=list(DAGGERHEART_COMMUNITIES),
                value=init_comm,
                label="Community",
                new_value_mode="add-unique",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[150px]")
            trans_sel = ui.select(
                options=[""] + list(DAGGERHEART_TRANSFORMATIONS),
                value=init_trans,
                label="Transformation (Hope & Fear, optional)",
                new_value_mode="add-unique",
                with_input=True,
            ).props("dense outlined dark").classes("flex-1 min-w-[180px]")

        # Optional Multiclass (Edit mode or Level 5+)
        mc_cls_in = None
        mc_sub_in = None
        mc_dom_in = None
        if is_edit:
            with ui.expansion("Multiclassing (Level 5+ Optional)", value=bool(init.get("multiclass_class"))).classes(
                "w-full rounded bg-slate-900/60 border border-slate-800"
            ):
                with ui.row().classes("w-full gap-2 flex-wrap p-2"):
                    mc_cls_in = ui.select(
                        options=[""] + class_names,
                        value=str(init.get("multiclass_class") or ""),
                        label="Multiclass",
                    ).props("dense outlined dark").classes("flex-1 min-w-[140px]")
                    mc_sub_in = ui.input(
                        "Multiclass Subclass",
                        value=str(init.get("multiclass_subclass") or ""),
                    ).props("dense outlined dark").classes("flex-1 min-w-[140px]")
                    mc_dom_in = ui.select(
                        options=[""] + sorted(DAGGERHEART_DOMAINS.keys()),
                        value=str(init.get("multiclass_domain") or ""),
                        label="Bonus Domain",
                    ).props("dense outlined dark").classes("flex-1 min-w-[130px]")

        def _submit() -> None:
            nm = (name_in.value or "").strip()
            if not nm:
                notify_error("Character name is required.")
                return
            res: dict[str, Any] = {
                "name": nm,
                "pronouns": (pronouns_in.value or "").strip(),
                "level": max(1, min(10, int(lvl_in.value or 1))),
                "hero_class": str(cls_sel.value or "Bard").strip(),
                "subclass": str(sub_sel.value or "").strip(),
                "ancestry": str(anc_sel.value or "Human").strip(),
                "mixed_ancestry": str(mixed_sel.value or "").strip(),
                "community": str(comm_sel.value or "Wanderborne").strip(),
                "transformation": str(trans_sel.value or "").strip(),
            }
            if is_edit:
                res["multiclass_class"] = str(mc_cls_in.value or "").strip() if mc_cls_in else ""
                res["multiclass_subclass"] = str(mc_sub_in.value or "").strip() if mc_sub_in else ""
                res["multiclass_domain"] = str(mc_dom_in.value or "").strip() if mc_dom_in else ""
            _finish(res)
            dlg.close()

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("Cancel", on_click=lambda: (_finish(None), dlg.close()), color=None).props(
                "flat no-caps"
            ).classes("text-slate-400")
            ui.button(confirm_label, icon="check", on_click=_submit, color=None).props(
                "unelevated no-caps"
            ).classes("bg-purple-600 hover:bg-purple-500 text-white px-4")

        dlg.on("hide", lambda _: _finish(None))

    dlg.open()
    return await fut
