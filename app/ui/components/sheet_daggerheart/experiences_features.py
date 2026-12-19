"""
AI Helper Docstring
Purpose: Daggerheart bottom-half Character tab panels — Experiences (`+2` narrative modifiers with 1-click Spend 1 Hope), Class Hope Feature (1-click Spend 3 Hope) & Class Features + optional Class Resource tracker (Favor, Focus, Prayer Dice, Rally Die, etc.) + optional Beastbound Companion mini-card, Inventory & Consumables (auto-fillable from Core + Hope & Fear Loot/Consumable catalogs), Background/Connections/Biography Markdown editor, and the scoped `DAGGERHEART_DPCGL_FOOTER`.
Interactions:
- `app.schemas.card_systems.DAGGERHEART_DPCGL_FOOTER`: DPCGL attribution notice rendered strictly on Daggerheart sheets.
- `app.services.global_items_service.list_items`: Loot & Consumable catalog auto-fill.
- `app.ui.components.sheet.helpers.render_plain_markdown`: nh3-sanitized Markdown rendering.
"""

from __future__ import annotations

import uuid

from nicegui import context as nicegui_context, ui

from app.rule_systems import SheetStyle
from app.schemas.card_systems import DAGGERHEART_DPCGL_FOOTER
from app.schemas.daggerheart import DAGGERHEART_CLASS_DEFAULTS, DAGGERHEART_CLASS_DIE_OPTIONS
from app.services.global_items_service import list_items
from app.services.session import service_session
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success


def _render_daggerheart_experiences_and_features(state, char_id, user, _save):
    """Render Experiences, Class Features / Class Resource / Companion, Inventory, and DPCGL footer."""

    async def _spend_hope(cost: int, label: str) -> None:
        cs = state["cs"]
        if int(cs.hope_current) < cost:
            notify_error(f"Not enough Hope (need {cost}, have {cs.hope_current}).")
            return
        await _save({"hope_current": int(cs.hope_current) - cost})
        notify_success(f"Spent {cost} Hope — {label}")

    # ------------------------------------------------------------------
    # Experiences Editor
    # ------------------------------------------------------------------
    def _open_experience_dialog(existing: dict | None = None) -> None:
        init = dict(existing or {})
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Experience" if existing else "Add Experience").classes("text-lg font-bold text-white")
            nm_in = ui.input(
                "Experience Phrase *",
                value=str(init.get("name") or ""),
                placeholder="e.g. Former Guild Smuggler, Raised by Wolves, Silver Tongue",
            ).props("dense outlined dark autofocus").classes("w-full")
            mod_in = ui.number(
                "Modifier",
                value=int(init.get("modifier") if init.get("modifier") is not None else 2),
                min=-5,
                max=20,
                step=1,
            ).props("dense outlined dark").classes("w-32")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Experience phrase is required.")
                    return
                cs = state["cs"]
                exps = [e.model_dump() for e in (cs.experiences or [])]
                entry = {"id": str(init.get("id") or uuid.uuid4()), "name": nm, "modifier": int(mod_in.value or 2)}
                replaced = False
                for i, e in enumerate(exps):
                    if e["id"] == entry["id"]:
                        exps[i] = entry
                        replaced = True
                        break
                if not replaced:
                    exps.append(entry)
                await _save({"experiences": exps})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    # ------------------------------------------------------------------
    # Class Feature & Class Resource Editor
    # ------------------------------------------------------------------
    def _open_features_editor() -> None:
        cs = state["cs"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Class Features & Tracker").classes("text-lg font-bold text-white")
            hf_name = ui.input("Hope Feature Name", value=cs.hope_feature_name).props("dense outlined dark").classes("w-full")
            hf_md = ui.textarea("Hope Feature (3 Hope)", value=cs.hope_feature_md).props("dense outlined dark autogrow").classes("w-full")
            cf_md = ui.textarea("Class Features (Markdown)", value=cs.class_feature_md).props("dense outlined dark autogrow").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                res_nm = ui.input(
                    "Class Resource Name (optional)",
                    value=cs.class_resource_name,
                    placeholder="e.g. Favor, Focus, Prayer Dice, Rally Die",
                ).props("dense outlined dark").classes("flex-[2]")
                res_mx = ui.number("Max", value=cs.class_resource_max, min=0, max=99, step=1).props("dense outlined dark").classes("w-24")
            die_opts: dict[str, str] = {"": "None"}
            for d in DAGGERHEART_CLASS_DIE_OPTIONS:
                die_opts[d] = d
            cur_die = (cs.class_resource_die or "").strip()
            if cur_die and cur_die not in die_opts:
                die_opts[cur_die] = cur_die
            with ui.row().classes("w-full gap-2"):
                die_lbl_in = ui.input(
                    "Class Die Label (optional)",
                    value=cs.class_resource_die_label,
                    placeholder="e.g. Patron Die, Combo Die (blank uses resource name)",
                ).props("dense outlined dark").classes("flex-[2]")
                die_sel = ui.select(
                    options=die_opts,
                    value=cur_die if cur_die in die_opts else "",
                    label="Die Type",
                ).props("dense outlined dark").classes("w-28")
            with ui.row().classes("w-full gap-2"):
                bf_in = ui.input("Active Beastform (Druid)", value=cs.active_beastform).props("dense outlined dark").classes("flex-1")
                st_in = ui.input("Active Martial Stance (Brawler)", value=cs.active_stance).props("dense outlined dark").classes("flex-1")
            comp_sw = ui.switch("Enable Beastbound Ranger Companion Panel", value=bool(cs.companion.enabled)).props("dense").classes("text-xs text-slate-300")

            async def _commit() -> None:
                comp = cs.companion.model_dump()
                comp["enabled"] = bool(comp_sw.value)
                await _save(
                    {
                        "hope_feature_name": (hf_name.value or "").strip(),
                        "hope_feature_md": (hf_md.value or "").strip(),
                        "class_feature_md": (cf_md.value or "").strip(),
                        "class_resource_name": (res_nm.value or "").strip(),
                        "class_resource_max": max(0, int(res_mx.value or 0)),
                        "class_resource_die_label": (die_lbl_in.value or "").strip(),
                        "class_resource_die": str(die_sel.value or "").strip(),
                        "active_beastform": (bf_in.value or "").strip(),
                        "active_stance": (st_in.value or "").strip(),
                        "companion": comp,
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    def _open_companion_editor() -> None:
        comp = state["cs"].companion
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Ranger Companion").classes("text-lg font-bold text-white")
            with ui.row().classes("w-full gap-2"):
                nm = ui.input("Name", value=comp.name).props("dense outlined dark").classes("flex-1")
                sp = ui.input("Species", value=comp.species, placeholder="e.g. Wolf, Hawk").props("dense outlined dark").classes("flex-1")
            with ui.row().classes("w-full gap-2"):
                ev = ui.number("Evasion", value=comp.evasion, min=0, max=40, step=1).props("dense outlined dark").classes("flex-1")
                smx = ui.number("Max Stress", value=comp.stress_max, min=1, max=20, step=1).props("dense outlined dark").classes("flex-1")
            with ui.row().classes("w-full gap-2"):
                atk = ui.input("Attack", value=comp.attack_name, placeholder="e.g. Bite, Talons").props("dense outlined dark").classes("flex-1")
                rng = ui.input("Range", value=comp.attack_range).props("dense outlined dark").classes("w-28")
                die = ui.input("Damage Die", value=comp.damage_die, placeholder="d6").props("dense outlined dark").classes("w-24")

            async def _commit() -> None:
                upd = comp.model_dump()
                upd.update(
                    {
                        "enabled": True,
                        "name": (nm.value or "").strip(),
                        "species": (sp.value or "").strip(),
                        "evasion": max(0, int(ev.value or 10)),
                        "stress_max": max(1, int(smx.value or 3)),
                        "attack_name": (atk.value or "").strip(),
                        "attack_range": (rng.value or "Melee").strip(),
                        "damage_die": (die.value or "d6").strip(),
                    }
                )
                await _save({"companion": upd})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    # ------------------------------------------------------------------
    # Loot & Consumables Catalog Picker + Custom Item Editor
    # ------------------------------------------------------------------
    async def _open_loot_picker() -> None:
        async with service_session() as session:
            all_rows = list(await list_items(session, SheetStyle.DAGGERHEART, owner_id=user.id))
        pstate = {"kind": "All", "search": ""}

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[85vh] flex flex-col flex-nowrap p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between shrink-0"):
                ui.label("Add Daggerheart Loot or Consumable").classes("text-lg font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            with ui.row().classes("w-full gap-2 shrink-0"):
                kind_sel = ui.select(options=["All", "Item", "Consumable"], value="All", label="Type").props(
                    "dense outlined dark"
                ).classes("w-36")
                search_in = ui.input(placeholder="Search loot or consumable…").props(
                    "dense outlined dark clearable"
                ).classes("flex-1")

            async def _add_item_row(row) -> None:
                cs = state["cs"]
                inv = [it.model_dump() for it in (cs.inventory or [])]
                kind = "Consumable" if (row.is_consumable or (row.type or "").lower() == "consumable") else "Item"
                inv.append(
                    {
                        "id": str(uuid.uuid4()),
                        "name": row.name,
                        "kind": kind,
                        "quantity": 1,
                        "description": row.description or "",
                        "is_custom": False,
                    }
                )
                await _save({"inventory": inv})
                notify_success(f"Added {row.name}")

            @ui.refreshable
            def _loot_list():
                q = pstate["search"].lower()
                matches = []
                for r in all_rows:
                    rk = "Consumable" if (r.is_consumable or (r.type or "").lower() == "consumable") else "Item"
                    if pstate["kind"] != "All" and rk != pstate["kind"]:
                        continue
                    if q and q not in f"{r.name} {r.description or ''}".lower():
                        continue
                    matches.append((r, rk))
                if not matches:
                    ui.label("No matching loot found.").classes("text-xs text-slate-400 p-4")
                    return
                for r, rk in matches[:100]:
                    with ui.row().classes(
                        "w-full items-center justify-between gap-2 p-2 rounded bg-slate-900/70 border border-slate-800"
                    ):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            with ui.row().classes("items-center gap-1.5"):
                                ui.label(r.name).classes("text-xs font-bold text-white")
                                ui.badge(rk, color="teal-9" if rk == "Consumable" else "blue-grey-8").classes("text-[9px]")
                            if r.description:
                                ui.label(r.description).classes("text-[11px] text-slate-400 leading-snug")
                        ui.button("Add", on_click=lambda item=r: _add_item_row(item), color=None).props(
                            "unelevated dense no-caps size=xs"
                        ).classes("bg-purple-600 text-white px-3 shrink-0")

            def _refilter() -> None:
                pstate["kind"] = str(kind_sel.value or "All")
                pstate["search"] = str(search_in.value or "").strip()
                _loot_list.refresh()

            kind_sel.on_value_change(lambda _: _refilter())
            search_in.on_value_change(lambda _: _refilter())

            with ui.scroll_area().classes("w-full h-[48vh] pr-2"):
                with ui.column().classes("w-full gap-1.5"):
                    _loot_list()

            with ui.row().classes("w-full justify-between items-center pt-1 border-t border-slate-800 shrink-0"):
                ui.button(
                    "Custom Item",
                    icon="add",
                    on_click=lambda: (dlg.close(), _open_custom_item_dialog()),
                    color=None,
                ).props("outline dense no-caps size=sm").classes("text-purple-200 border-purple-700")
                ui.button("Done", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")
        dlg.open()

    def _open_custom_item_dialog() -> None:
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Add Custom Item / Consumable").classes("text-lg font-bold text-white")
            nm_in = ui.input("Name *").props("dense outlined dark autofocus").classes("w-full")
            with ui.row().classes("w-full gap-2"):
                kind_in = ui.select(options=["Item", "Consumable", "Class Item"], value="Item", label="Kind").props("dense outlined dark").classes("flex-1")
                qty_in = ui.number("Qty", value=1, min=1, max=999, step=1).props("dense outlined dark").classes("w-24")
            desc_in = ui.textarea("Description").props("dense outlined dark autogrow").classes("w-full")

            async def _commit() -> None:
                nm = (nm_in.value or "").strip()
                if not nm:
                    notify_error("Item name is required.")
                    return
                cs = state["cs"]
                inv = [it.model_dump() for it in (cs.inventory or [])]
                inv.append(
                    {
                        "id": str(uuid.uuid4()),
                        "name": nm,
                        "kind": str(kind_in.value or "Item"),
                        "quantity": max(1, int(qty_in.value or 1)),
                        "description": (desc_in.value or "").strip(),
                        "is_custom": True,
                    }
                )
                await _save({"inventory": inv})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Add", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    @ui.refreshable
    def _section():
        cs = state["cs"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-12 gap-4 items-start"):
            # Left (5 cols): Experiences + Inventory & Consumables
            with ui.column().classes("lg:col-span-5 w-full gap-4"):
                # Experiences Card
                with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        with ui.column().classes("gap-0"):
                            ui.label("Experiences").classes("text-base font-bold text-white")
                            ui.label("Spend 1 Hope to add an Experience modifier to a relevant roll.").classes("text-[11px] text-slate-400")
                        ui.button("+ Add", on_click=lambda: _open_experience_dialog(None), color=None).props(
                            "flat dense no-caps size=sm"
                        ).classes("text-purple-300")

                    if not cs.experiences:
                        ui.label("No Experiences added yet.").classes("text-xs italic text-slate-500")
                    for exp in cs.experiences:
                        mod_str = f"+{exp.modifier}" if exp.modifier >= 0 else str(exp.modifier)
                        with ui.row().classes(
                            "w-full items-center justify-between gap-2 px-2.5 py-1.5 rounded bg-[#141420] border border-slate-800"
                        ):
                            with ui.row().classes("items-center gap-2 min-w-0 flex-1"):
                                ui.badge(mod_str, color="deep-purple-8").classes("text-xs font-bold shrink-0")
                                ui.label(exp.name or "(Unnamed Experience)").classes("text-xs font-semibold text-slate-100 truncate")
                            with ui.row().classes("items-center gap-0.5 shrink-0"):
                                ui.button(
                                    "1 Hope",
                                    on_click=lambda e=exp: _spend_hope(1, f"Experience: {e.name} ({mod_str})"),
                                    color=None,
                                ).props("outline dense no-caps size=xs").classes("text-amber-200 border-amber-700/70 px-1.5")
                                ui.button(
                                    icon="edit",
                                    on_click=lambda e=exp.model_dump(): _open_experience_dialog(e),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-400 hover:text-white")
                                ui.button(
                                    icon="delete_outline",
                                    on_click=lambda eid=exp.id: _save(
                                        {"experiences": [e.model_dump() for e in cs.experiences if e.id != eid]}
                                    ),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400")

                # Inventory & Consumables Card
                with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label("Inventory & Consumables").classes("text-base font-bold text-white")
                        ui.button("+ Loot / Item", on_click=_open_loot_picker, color=None).props(
                            "flat dense no-caps size=sm"
                        ).classes("text-purple-300")

                    if not cs.inventory:
                        ui.label("Pack is empty.").classes("text-xs italic text-slate-500")
                    for item in cs.inventory:
                        with ui.row().classes(
                            "w-full items-start justify-between gap-2 p-2 rounded bg-[#141420] border border-slate-800"
                        ):
                            with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                    ui.label(item.name).classes("text-xs font-bold text-slate-100")
                                    ui.badge(
                                        item.kind,
                                        color="teal-9" if item.kind == "Consumable" else "blue-grey-8",
                                    ).classes("text-[9px]")
                                if item.description:
                                    ui.label(item.description).classes("text-[11px] text-slate-400 leading-snug")
                            with ui.row().classes("items-center gap-0.5 shrink-0"):
                                async def _adj_qty(iid=item.id, delta=-1):
                                    inv_l = [it.model_dump() for it in cs.inventory]
                                    for it in inv_l:
                                        if it["id"] == iid:
                                            it["quantity"] = max(0, int(it["quantity"]) + delta)
                                    await _save({"inventory": inv_l})

                                ui.button(icon="remove", on_click=lambda iid=item.id: _adj_qty(iid, -1), color=None).props(
                                    "flat round dense size=xs"
                                ).classes("text-slate-400")
                                ui.label(f"×{item.quantity}").classes("text-xs font-bold text-slate-200 w-6 text-center")
                                ui.button(icon="add", on_click=lambda iid=item.id: _adj_qty(iid, 1), color=None).props(
                                    "flat round dense size=xs"
                                ).classes("text-slate-300")
                                ui.button(
                                    icon="delete_outline",
                                    on_click=lambda iid=item.id: _save(
                                        {"inventory": [it.model_dump() for it in cs.inventory if it.id != iid]}
                                    ),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-rose-400")

            # Right (7 cols): Class Hope Feature, Class Features, Class Resource, Companion, Background/Connections
            with ui.column().classes("lg:col-span-7 w-full gap-4"):
                with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label(f"{cs.hero_class} Features").classes("text-base font-bold text-white")
                        ui.button("Edit", icon="edit", on_click=_open_features_editor, color=None).props(
                            "flat dense no-caps size=sm"
                        ).classes("text-purple-300")

                    # Class Hope Feature callout
                    if cs.hope_feature_name or cs.hope_feature_md:
                        with ui.column().classes(
                            "w-full gap-1 p-3 rounded-lg bg-amber-950/30 border border-amber-700/50"
                        ):
                            with ui.row().classes("w-full items-center justify-between gap-2"):
                                ui.label(
                                    f"Hope Feature: {cs.hope_feature_name or 'Class Hope Feature'}"
                                ).classes("text-xs font-bold text-amber-300 uppercase tracking-wide")
                                ui.button(
                                    "Spend 3 Hope",
                                    icon="auto_awesome",
                                    on_click=lambda: _spend_hope(3, cs.hope_feature_name or "Class Hope Feature"),
                                    color=None,
                                ).props("unelevated dense no-caps size=xs").classes("bg-amber-600 text-slate-950 font-bold px-2")
                            if cs.hope_feature_md:
                                with ui.element("div").classes("w-full text-xs text-amber-100 leading-relaxed"):
                                    render_plain_markdown(cs.hope_feature_md)

                    # Optional Class Resource & Class Die Tracker (Favor + Patron Die, Focus + Combo Die, Rally Die, etc.)
                    if cs.class_resource_name or cs.class_resource_die:
                        cls_meta = DAGGERHEART_CLASS_DEFAULTS.get(cs.hero_class, {})
                        die_hint = str(cls_meta.get("class_resource_die_hint") or "")

                        async def _set_class_die(new_die: str) -> None:
                            upd: dict = {"class_resource_die": new_die}
                            if new_die and not (cs.class_resource_die_label or "").strip():
                                def_lbl = str(cls_meta.get("class_resource_die_label") or "")
                                if def_lbl:
                                    upd["class_resource_die_label"] = def_lbl
                            await _save(upd)

                        with ui.row().classes(
                            "w-full items-center justify-between gap-2 flex-wrap px-3 py-2 rounded bg-purple-950/30 border border-purple-700/50"
                        ):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                if cs.class_resource_name:
                                    ui.label(cs.class_resource_name).classes("text-xs font-bold text-purple-200")
                                    if cs.class_resource_max:
                                        ui.label(f"{cs.class_resource_current} / {cs.class_resource_max}").classes(
                                            "text-sm font-extrabold text-white"
                                        )
                                    else:
                                        ui.label(str(cs.class_resource_current)).classes("text-sm font-extrabold text-white")

                                cur_die_val = (cs.class_resource_die or "").strip()
                                cur_die_lbl = (cs.class_resource_die_label or "").strip()
                                if cur_die_val:
                                    die_btn_text = f"{cur_die_lbl}: {cur_die_val}" if cur_die_lbl else cur_die_val
                                    die_tip = (
                                        f"Click to change die size • {die_hint}"
                                        if die_hint
                                        else "Click to change class die size"
                                    )
                                    with ui.button(
                                        die_btn_text,
                                        icon="casino",
                                        color=None,
                                    ).props("outline dense no-caps size=xs icon-right=arrow_drop_down").classes(
                                        "text-indigo-200 border-indigo-500/70 bg-indigo-950/50 px-2 font-bold"
                                    ) as die_btn:
                                        die_btn.tooltip(die_tip)
                                        with ui.menu().classes("bg-[#1b1b2b] border border-slate-700 text-slate-200"):
                                            for opt in DAGGERHEART_CLASS_DIE_OPTIONS:
                                                is_cur = cur_die_val.lower() == opt
                                                ui.menu_item(
                                                    opt,
                                                    on_click=lambda d=opt: _set_class_die(d),
                                                ).classes(
                                                    "text-xs font-bold text-purple-300 bg-purple-950/60"
                                                    if is_cur
                                                    else "text-xs"
                                                )
                                            ui.separator().classes("bg-slate-700")
                                            ui.menu_item(
                                                "Clear Die",
                                                on_click=lambda: _set_class_die(""),
                                            ).classes("text-xs text-rose-300")
                                elif cs.class_resource_name:
                                    add_tip = (
                                        f"Set class die • {die_hint}"
                                        if die_hint
                                        else "Set a class die (e.g. Patron Die, Rally Die, Combo Die)"
                                    )
                                    with ui.button(
                                        "+ Die",
                                        icon="casino",
                                        color=None,
                                    ).props("flat dense no-caps size=xs").classes(
                                        "text-slate-400 hover:text-indigo-200 px-1.5"
                                    ) as add_die_btn:
                                        add_die_btn.tooltip(add_tip)
                                        with ui.menu().classes("bg-[#1b1b2b] border border-slate-700 text-slate-200"):
                                            for opt in DAGGERHEART_CLASS_DIE_OPTIONS:
                                                ui.menu_item(
                                                    opt,
                                                    on_click=lambda d=opt: _set_class_die(d),
                                                ).classes("text-xs")

                            if cs.class_resource_name:
                                with ui.row().classes("items-center gap-1"):
                                    ui.button(
                                        icon="remove",
                                        on_click=lambda: _save({"class_resource_current": max(0, int(cs.class_resource_current) - 1)}),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-300")
                                    ui.button(
                                        icon="add",
                                        on_click=lambda: _save(
                                            {
                                                "class_resource_current": (
                                                    min(int(cs.class_resource_max), int(cs.class_resource_current) + 1)
                                                    if cs.class_resource_max
                                                    else int(cs.class_resource_current) + 1
                                                )
                                            }
                                        ),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-purple-200")

                    if cs.active_beastform or cs.active_stance:
                        with ui.row().classes("w-full gap-2 flex-wrap"):
                            if cs.active_beastform:
                                ui.badge(f"Active Beastform: {cs.active_beastform}", color="teal-9").classes("text-xs")
                            if cs.active_stance:
                                ui.badge(f"Active Stance: {cs.active_stance}", color="orange-9").classes("text-xs")

                    if cs.class_feature_md:
                        with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                            render_plain_markdown(cs.class_feature_md)

                # Optional Beastbound Ranger Companion Panel
                if cs.companion.enabled:
                    comp = cs.companion
                    with ui.card().classes("w-full p-4 gap-2 bg-[#1a1a28] border border-emerald-800/60"):
                        with ui.row().classes("w-full items-center justify-between"):
                            ui.label(
                                f"Companion: {comp.name or 'Unnamed'}" + (f" ({comp.species})" if comp.species else "")
                            ).classes("text-sm font-bold text-emerald-300")
                            ui.button("Edit", icon="edit", on_click=_open_companion_editor, color=None).props(
                                "flat dense no-caps size=xs"
                            ).classes("text-emerald-300")
                        ui.label(
                            f"Evasion {comp.evasion} • Attack: {comp.attack_name or 'Strike'} ({comp.attack_range}, {comp.damage_die}) • "
                            f"Stress: {comp.stress_marked}/{comp.stress_max}"
                        ).classes("text-xs text-slate-300")

        # Scoped DPCGL Attribution Footer (rendered strictly on Daggerheart sheets)
        ui.label(DAGGERHEART_DPCGL_FOOTER).classes(
            "w-full text-center text-[11px] text-slate-500 pt-3 pb-2"
        )

    _section()
    return _section


def _render_daggerheart_background_card(state, char_id, user, _save):
    """Render Daggerheart Background, Connections & Biography card (mounted on the Notes tab)."""

    def _open_narrative_editor() -> None:
        cs = state["cs"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Background, Connections & Biography").classes("text-lg font-bold text-white")
            bg_in = ui.textarea("Background Answers (Markdown)", value=cs.background_md).props("dense outlined dark autogrow").classes("w-full")
            conn_in = ui.textarea("Party Connections (Markdown)", value=cs.connections_md).props("dense outlined dark autogrow").classes("w-full")
            bio_in = ui.textarea("Appearance & Biography (Markdown)", value=cs.biography_md).props("dense outlined dark autogrow").classes("w-full")

            async def _commit() -> None:
                await _save(
                    {
                        "background_md": (bg_in.value or "").strip(),
                        "connections_md": (conn_in.value or "").strip(),
                        "biography_md": (bio_in.value or "").strip(),
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    @ui.refreshable
    def _section():
        cs = state["cs"]
        with ui.card().classes("w-full p-4 gap-2.5 bg-[#1a1a28] border border-slate-700/70"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Background, Connections & Biography").classes("text-base font-bold text-white")
                ui.button("Edit", icon="edit", on_click=_open_narrative_editor, color=None).props(
                    "flat dense no-caps size=sm"
                ).classes("text-purple-300")

            if not (cs.background_md or cs.connections_md or cs.biography_md):
                ui.label("Click Edit to record your Background answers, Party Connections, or character appearance.").classes(
                    "text-xs italic text-slate-500"
                )
            else:
                if cs.background_md:
                    ui.label("Background").classes("text-[11px] font-bold uppercase text-purple-300")
                    with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                        render_plain_markdown(cs.background_md)
                if cs.connections_md:
                    ui.label("Connections").classes("text-[11px] font-bold uppercase text-purple-300 mt-1")
                    with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                        render_plain_markdown(cs.connections_md)
                if cs.biography_md:
                    ui.label("Appearance & Biography").classes("text-[11px] font-bold uppercase text-purple-300 mt-1")
                    with ui.element("div").classes("w-full text-xs text-slate-200 leading-relaxed"):
                        render_plain_markdown(cs.biography_md)

    _section()
    return _section
