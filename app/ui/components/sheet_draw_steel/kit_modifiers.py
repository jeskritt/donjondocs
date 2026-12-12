"""
AI Helper Docstring
Purpose: Draw Steel Kit / Combat Modifiers card (`_render_draw_steel_kits`). Tracks Kits, Enchantments, Prayers, Augmentations, and Wards (supporting Tactician dual-kits cleanly), shows combined Melee/Ranged tier damage bonuses (`≤11 / 12-16 / 17+`), and includes a "Pick Kit from Catalog" auto-fill modal that populates modifier stats AND optionally adds & pins the Kit's Signature Ability card into `character_cards`.
Interactions:
- `app.services.card_service`: lists `GlobalCard(card_type='kit')` & adds the Kit's Signature Ability to the hero's deck.
- `app.services.character_seeding.modifier_from_kit_card`: converts a Kit catalog card into a `DrawSteelModifier` dict.
"""

from __future__ import annotations

import uuid

from nicegui import context as nicegui_context, ui

from app.rule_systems import SheetStyle
from app.services.card_service import add_card_from_catalog, list_global_cards
from app.services.character_seeding import modifier_from_kit_card
from app.services.session import service_session
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success


_MODIFIER_KINDS = ("Kit", "Enchantment", "Prayer", "Augmentation", "Ward", "Other")


def _render_draw_steel_kits(state, char_id, user, _save):
    """Render the active Kits & Combat Modifiers card on the Draw Steel Character tab."""

    async def _open_kit_picker() -> None:
        async with service_session() as session:
            kit_rows = list(
                await list_global_cards(
                    session,
                    user,
                    source=SheetStyle.DRAW_STEEL.value,
                    card_type="kit",
                    limit=200,
                )
            )
        if not kit_rows:
            notify_error("No Kits found in catalog. Run Admin -> Reseed Global Data or add a custom modifier.")
            return

        kit_by_title = {r.title: r for r in kit_rows}
        selected_title = {"val": kit_rows[0].title}

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Pick Kit from Catalog").classes("text-lg font-bold text-white")
            kit_sel = ui.select(
                options=list(kit_by_title.keys()),
                value=selected_title["val"],
                label="Kit",
                with_input=True,
            ).props("dense outlined dark").classes("w-full")

            pin_sig_chk = ui.checkbox(
                "Also add & pin this Kit's Signature Ability card to my Cards deck",
                value=True,
            ).props("dense").classes("text-xs text-slate-200")

            @ui.refreshable
            def _kit_preview():
                row = kit_by_title.get(selected_title["val"])
                if row is None:
                    return
                with ui.card().classes("w-full p-3 bg-slate-900/80 border border-slate-700/70 gap-1.5"):
                    ui.label(f"{row.title} ({row.subtype})").classes("text-sm font-bold text-amber-300")
                    if row.body_md:
                        with ui.element("div").classes("text-xs text-slate-200"):
                            render_plain_markdown(row.body_md)

            _kit_preview()

            def _on_pick(e) -> None:
                selected_title["val"] = str(e.value or "")
                _kit_preview.refresh()

            kit_sel.on_value_change(_on_pick)

            async def _apply() -> None:
                row = kit_by_title.get(selected_title["val"])
                if row is None:
                    return
                mod_dict = modifier_from_kit_card(row)
                mods = [m.model_dump() for m in state["cs"].modifiers]
                mods.append(mod_dict)
                await _save({"modifiers": mods})

                if pin_sig_chk.value:
                    sig_title = str((row.meta or {}).get("signature_ability_title") or "").strip()
                    if sig_title:
                        async with service_session() as session:
                            ab_rows = await list_global_cards(
                                session,
                                user,
                                source=SheetStyle.DRAW_STEEL.value,
                                card_type="ability",
                                search=sig_title,
                                limit=25,
                            )
                            match = next((a for a in ab_rows if a.title.lower() == sig_title.lower()), None)
                            if match is not None:
                                await add_card_from_catalog(session, char_id, match.id, user, zone="pinned")
                        reload_cards = state.get("reload_cards_deck")
                        if callable(reload_cards):
                            await reload_cards()

                notify_success(f"Added Kit '{row.title}'")
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Add Kit", icon="add", on_click=_apply, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    def _open_modifier_editor(existing_id: str | None = None) -> None:
        cs = state["cs"]
        existing = next((m for m in cs.modifiers if m.id == existing_id), None) if existing_id else None
        is_edit = existing is not None

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Modifier" if is_edit else "Add Custom Kit / Modifier").classes("text-lg font-bold text-white")

            with ui.row().classes("w-full gap-2"):
                name_in = ui.input("Name *", value=(existing.name if existing else "")).props(
                    "dense outlined dark"
                ).classes("flex-[2]")
                kind_sel = ui.select(
                    options=list(_MODIFIER_KINDS),
                    value=(existing.modifier_kind if existing else "Kit"),
                    label="Kind",
                ).props("dense outlined dark").classes("flex-1")

            with ui.row().classes("w-full gap-2"):
                wpn_in = ui.input("Weapon / Implement", value=(existing.weapon_implement if existing else "")).props(
                    "dense outlined dark"
                ).classes("flex-1")
                arm_in = ui.input("Armor / Ward", value=(existing.armor if existing else "")).props(
                    "dense outlined dark"
                ).classes("flex-1")

            with ui.row().classes("w-full gap-2 flex-wrap"):
                stam_in = ui.number("Stamina / Echelon", value=(existing.stamina_per_echelon if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("w-32")
                spd_in = ui.number("Speed +", value=(existing.speed_bonus if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("w-24")
                stb_in = ui.number("Stability +", value=(existing.stability_bonus if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("w-28")
                dis_in = ui.number("Disengage +", value=(existing.disengage_bonus if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("w-28")

            with ui.row().classes("w-full gap-2 flex-wrap"):
                mdmg_in = ui.input(
                    "Melee Dmg (+t1/+t2/+t3)",
                    value=(existing.melee_damage_bonus if existing else ""),
                    placeholder="+2/+2/+2",
                ).props("dense outlined dark").classes("flex-1 min-w-[140px]")
                rdmg_in = ui.input(
                    "Ranged Dmg (+t1/+t2/+t3)",
                    value=(existing.ranged_damage_bonus if existing else ""),
                    placeholder="+1/+1/+1",
                ).props("dense outlined dark").classes("flex-1 min-w-[140px]")

            with ui.row().classes("w-full gap-2"):
                mdist_in = ui.number("Melee Dist +", value=(existing.melee_distance_bonus if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                rdist_in = ui.number("Ranged Dist +", value=(existing.ranged_distance_bonus if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                area_in = ui.number("Area +", value=(existing.area_bonus if existing else 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")

            ben_in = ui.textarea(
                "Benefits / Notes (Markdown)",
                value=(existing.benefits_md if existing else ""),
            ).props("dense outlined dark autogrow").classes("w-full")

            async def _commit() -> None:
                title = (name_in.value or "").strip()
                if not title:
                    notify_error("Modifier name is required.")
                    return
                entry = {
                    "id": existing.id if existing else str(uuid.uuid4()),
                    "name": title,
                    "modifier_kind": str(kind_sel.value or "Kit"),
                    "weapon_implement": (wpn_in.value or "").strip(),
                    "armor": (arm_in.value or "").strip(),
                    "stamina_per_echelon": int(stam_in.value or 0),
                    "speed_bonus": int(spd_in.value or 0),
                    "stability_bonus": int(stb_in.value or 0),
                    "disengage_bonus": int(dis_in.value or 0),
                    "melee_damage_bonus": (mdmg_in.value or "").strip(),
                    "ranged_damage_bonus": (rdmg_in.value or "").strip(),
                    "melee_distance_bonus": int(mdist_in.value or 0),
                    "ranged_distance_bonus": int(rdist_in.value or 0),
                    "area_bonus": int(area_in.value or 0),
                    "benefits_md": (ben_in.value or "").strip(),
                    "active": existing.active if existing else True,
                }
                mods = [m.model_dump() for m in state["cs"].modifiers]
                if is_edit:
                    mods = [entry if m["id"] == existing.id else m for m in mods]
                else:
                    mods.append(entry)
                await _save({"modifiers": mods})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    async def _toggle_active(mod_id: str) -> None:
        mods = [m.model_dump() for m in state["cs"].modifiers]
        for m in mods:
            if m["id"] == mod_id:
                m["active"] = not bool(m.get("active", True))
        await _save({"modifiers": mods})

    async def _delete_mod(mod_id: str) -> None:
        mods = [m.model_dump() for m in state["cs"].modifiers if m.id != mod_id]
        await _save({"modifiers": mods})

    @ui.refreshable
    def _section():
        cs = state["cs"]
        bonuses = state["vd"]["combat_bonuses"]

        with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("shield", size="18px").classes("text-amber-400")
                    ui.label("Kit & Combat Modifiers").classes("text-base font-bold text-white")
                with ui.row().classes("items-center gap-1.5"):
                    ui.button("Pick Kit", icon="auto_awesome", on_click=_open_kit_picker, color=None).props(
                        "unelevated dense no-caps size=sm"
                    ).classes("bg-amber-700 hover:bg-amber-600 text-white px-2.5")
                    ui.button("Custom Modifier", icon="add", on_click=lambda: _open_modifier_editor(None), color=None).props(
                        "outline dense no-caps size=sm"
                    ).classes("text-slate-200 border-slate-600 px-2.5")

            # Active combined combat damage / bonus summary
            if bonuses["active_count"] > 0:
                with ui.row().classes(
                    "w-full gap-3 flex-wrap px-3 py-2 rounded-lg bg-slate-900/80 border border-slate-800 text-xs"
                ):
                    if bonuses["melee_damage_display"]:
                        ui.label(f"Melee Dmg: {bonuses['melee_damage_display']}").classes("font-bold text-rose-300")
                    if bonuses["ranged_damage_display"]:
                        ui.label(f"Ranged Dmg: {bonuses['ranged_damage_display']}").classes("font-bold text-sky-300")
                    if bonuses["stamina_bonus"]:
                        ui.label(f"Stamina +{bonuses['stamina_bonus']}").classes("font-semibold text-emerald-300")
                    if bonuses["speed_bonus"]:
                        ui.label(f"Speed +{bonuses['speed_bonus']}").classes("font-semibold text-amber-300")
                    if bonuses["stability_bonus"]:
                        ui.label(f"Stability +{bonuses['stability_bonus']}").classes("font-semibold text-purple-300")
                    if bonuses["disengage_bonus"]:
                        ui.label(f"Disengage +{bonuses['disengage_bonus']}").classes("font-semibold text-cyan-300")
                    if bonuses["melee_distance_bonus"]:
                        ui.label(f"Melee Dist +{bonuses['melee_distance_bonus']}").classes("text-slate-300")
                    if bonuses["ranged_distance_bonus"]:
                        ui.label(f"Ranged Dist +{bonuses['ranged_distance_bonus']}").classes("text-slate-300")
                    if bonuses["area_bonus"]:
                        ui.label(f"Area +{bonuses['area_bonus']}").classes("text-slate-300")

            if not cs.modifiers:
                ui.label(
                    "No Kit or Modifier active. Pick a Kit from the catalog or add an Enchantment, Prayer, Augmentation, or Ward."
                ).classes("text-xs text-slate-400")
                return

            with ui.column().classes("w-full gap-2"):
                for mod in cs.modifiers:
                    row_opacity = "" if mod.active else " opacity-50"
                    with ui.card().classes(
                        f"w-full p-3 gap-1.5 bg-[#141420] border border-slate-700/70{row_opacity}"
                    ):
                        with ui.row().classes("w-full items-center justify-between gap-2"):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.label(mod.name).classes("text-sm font-bold text-white")
                                ui.badge(mod.modifier_kind, color="amber-9").classes("text-[10px]")
                                if mod.weapon_implement:
                                    ui.label(mod.weapon_implement).classes("text-xs text-slate-400")
                            with ui.row().classes("items-center gap-1"):
                                ui.switch(
                                    value=mod.active,
                                    on_change=lambda _, mid=mod.id: _toggle_active(mid),
                                ).props("dense").tooltip("Active / Inactive")
                                ui.button(
                                    icon="edit",
                                    on_click=lambda mid=mod.id: _open_modifier_editor(mid),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-400")
                                ui.button(
                                    icon="delete_outline",
                                    on_click=lambda mid=mod.id: _delete_mod(mid),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-500 hover:text-red-400")

                        if mod.benefits_md:
                            with ui.element("div").classes("text-xs text-slate-300"):
                                render_plain_markdown(mod.benefits_md)

    _section()
    return _section
