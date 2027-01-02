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

from app.builders.draw_steel import modifier_from_treasure_card
from app.rule_systems import SheetStyle
from app.services.card_service import add_card_from_catalog, list_global_cards
from app.services.character_seeding import modifier_from_kit_card
from app.services.session import service_session
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success


_MODIFIER_KINDS = ("Kit", "Treasure", "Enchantment", "Prayer", "Augmentation", "Ward", "Other")
_CARD_NOTE_SCOPES: dict[str, str] = {
    "none": "None (do not show on cards)",
    "melee_weapon": "Melee Weapon Abilities",
    "ranged_weapon": "Ranged Weapon Abilities",
    "ranged_ally": "Ranged Ally / Self Abilities",
    "weapon": "All Weapon Abilities",
    "magic": "Magic Abilities",
    "psionic": "Psionic Abilities",
    "area": "Area Abilities",
    "all_abilities": "All Abilities",
}
_MODIFIER_KIND_COLORS: dict[str, str] = {
    "Kit": "amber-9",
    "Treasure": "indigo-8",
    "Enchantment": "purple-8",
    "Prayer": "cyan-9",
    "Augmentation": "teal-9",
    "Ward": "blue-grey-8",
    "Other": "grey-8",
}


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
            ui.label("Add Kit from Catalog").classes("text-lg font-bold text-white")
            ui.label(
                "Adds a Kit to your active modifiers (Tactician Field Arsenal supports 2 active Kits — highest bonus of each type applies)."
            ).classes("text-xs text-slate-400")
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

    def _open_modifier_editor(existing_id: str | None = None, prefill: dict | None = None) -> None:
        cs = state["cs"]
        existing = next((m for m in cs.modifiers if m.id == existing_id), None) if existing_id else None
        is_edit = existing is not None
        seed = existing.model_dump() if existing is not None else dict(prefill or {})

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label(
                "Edit Modifier / Magic Item"
                if is_edit
                else ("Track Treasure Bonuses" if prefill else "Add Custom Modifier / Magic Item")
            ).classes("text-lg font-bold text-white")
            if prefill and not is_edit:
                ui.label(
                    f"Pre-filled from card text for Level {cs.level}. Review or adjust any bonuses before saving."
                ).classes("text-xs text-amber-200/90")

            with ui.row().classes("w-full gap-2"):
                name_in = ui.input(
                    "Name *",
                    value=str(seed.get("name") or ""),
                    placeholder="e.g. Bloodbound Band, Blade of the Luxurious Fop…",
                ).props("dense outlined dark").classes("flex-[2]")
                init_kind = str(seed.get("modifier_kind") or "Treasure")
                kind_sel = ui.select(
                    options=list(_MODIFIER_KINDS),
                    value=(init_kind if init_kind in _MODIFIER_KINDS else "Treasure"),
                    label="Kind",
                ).props("dense outlined dark").classes("flex-1")

            with ui.row().classes("w-full gap-2"):
                wpn_in = ui.input("Weapon / Implement", value=str(seed.get("weapon_implement") or "")).props(
                    "dense outlined dark"
                ).classes("flex-1")
                arm_in = ui.input("Armor / Ward / Slot", value=str(seed.get("armor") or "")).props(
                    "dense outlined dark"
                ).classes("flex-1")

            ui.label("Stamina & Recoveries").classes("text-[11px] font-bold uppercase tracking-wider text-emerald-300")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                stam_flat_in = ui.number(
                    "Flat Stamina +",
                    value=int(seed.get("stamina_bonus") or 0),
                    step=1,
                ).props("dense outlined dark").classes("flex-1 min-w-[110px]")
                stam_in = ui.number(
                    "Stamina / Ech",
                    value=int(seed.get("stamina_per_echelon") or 0),
                    step=1,
                ).props("dense outlined dark").classes("flex-1 min-w-[110px]")
                recov_in = ui.number(
                    "Recoveries +",
                    value=int(seed.get("recoveries_bonus") or 0),
                    step=1,
                ).props("dense outlined dark").classes("flex-1 min-w-[110px]")
                rval_in = ui.number(
                    "Recov Value +",
                    value=int(seed.get("recovery_value_bonus") or 0),
                    step=1,
                ).props("dense outlined dark").classes("flex-1 min-w-[110px]")

            ui.label("Movement & Tactical").classes("text-[11px] font-bold uppercase tracking-wider text-amber-300")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                spd_in = ui.number("Speed +", value=int(seed.get("speed_bonus") or 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1 min-w-[90px]")
                stb_in = ui.number("Stability +", value=int(seed.get("stability_bonus") or 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1 min-w-[90px]")
                dis_in = ui.number("Disengage +", value=int(seed.get("disengage_bonus") or 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1 min-w-[90px]")

            ui.label("Weapon Damage & Distance").classes("text-[11px] font-bold uppercase tracking-wider text-rose-300")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                mdmg_in = ui.input(
                    "Melee Dmg (+1 or +2/+2/+2)",
                    value=str(seed.get("melee_damage_bonus") or ""),
                    placeholder="+1 or +2/+2/+2",
                ).props("dense outlined dark").classes("flex-1 min-w-[140px]")
                rdmg_in = ui.input(
                    "Ranged Dmg (+1 or +1/+1/+1)",
                    value=str(seed.get("ranged_damage_bonus") or ""),
                    placeholder="+1 or +1/+1/+1",
                ).props("dense outlined dark").classes("flex-1 min-w-[140px]")

            with ui.row().classes("w-full gap-2 flex-wrap"):
                mdist_in = ui.number("Melee Dist +", value=int(seed.get("melee_distance_bonus") or 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1 min-w-[100px]")
                rdist_in = ui.number("Ranged Wpn Dist +", value=int(seed.get("ranged_distance_bonus") or 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1 min-w-[115px]")
                rally_dist_in = ui.number(
                    "Ranged Ally Dist +",
                    value=int(seed.get("ranged_ally_distance_bonus") or 0),
                    step=1,
                ).props("dense outlined dark").classes("flex-1 min-w-[115px]")
                area_in = ui.number("Area +", value=int(seed.get("area_bonus") or 0), step=1).props(
                    "dense outlined dark"
                ).classes("flex-1 min-w-[90px]")

            ui.label("Ability Card Label / Reminder").classes("text-[11px] font-bold uppercase tracking-wider text-indigo-300")
            init_scope = str(seed.get("card_note_scope") or "none")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                scope_sel = ui.select(
                    options=_CARD_NOTE_SCOPES,
                    value=(init_scope if init_scope in _CARD_NOTE_SCOPES else "none"),
                    label="Show Note On Cards",
                ).props("dense outlined dark").classes("w-52")
                cnote_in = ui.input(
                    "Card Note (shown on matching ability cards)",
                    value=str(seed.get("card_note") or ""),
                    placeholder="e.g. Shift 1 square whenever you deal rolled damage",
                ).props("dense outlined dark").classes("flex-1 min-w-[200px]")

            ben_in = ui.textarea(
                "Benefits / Notes (Markdown)",
                value=str(seed.get("benefits_md") or ""),
            ).props("dense outlined dark autogrow").classes("w-full")

            async def _commit() -> None:
                title = (name_in.value or "").strip()
                if not title:
                    notify_error("Modifier name is required.")
                    return
                cnote_val = (cnote_in.value or "").strip()
                scope_val = str(scope_sel.value or "none")
                # If the user typed a card note without picking a scope, default to melee_weapon or weapon?
                # Better: leave scope explicit, or if they picked none and typed a note, default to all_abilities so it's visible!
                if cnote_val and scope_val == "none":
                    if (mdmg_in.value or "").strip() and not (rdmg_in.value or "").strip():
                        scope_val = "melee_weapon"
                    elif (rdmg_in.value or "").strip() and not (mdmg_in.value or "").strip():
                        scope_val = "ranged_weapon"
                    else:
                        scope_val = "all_abilities"
                entry = {
                    "id": existing.id if existing else str(uuid.uuid4()),
                    "name": title,
                    "modifier_kind": str(kind_sel.value or "Treasure"),
                    "weapon_implement": (wpn_in.value or "").strip(),
                    "armor": (arm_in.value or "").strip(),
                    "stamina_bonus": int(stam_flat_in.value or 0),
                    "stamina_per_echelon": int(stam_in.value or 0),
                    "recoveries_bonus": int(recov_in.value or 0),
                    "recovery_value_bonus": int(rval_in.value or 0),
                    "speed_bonus": int(spd_in.value or 0),
                    "stability_bonus": int(stb_in.value or 0),
                    "disengage_bonus": int(dis_in.value or 0),
                    "melee_damage_bonus": (mdmg_in.value or "").strip(),
                    "ranged_damage_bonus": (rdmg_in.value or "").strip(),
                    "melee_distance_bonus": int(mdist_in.value or 0),
                    "ranged_distance_bonus": int(rdist_in.value or 0),
                    "ranged_ally_distance_bonus": int(rally_dist_in.value or 0),
                    "area_bonus": int(area_in.value or 0),
                    "card_note": cnote_val,
                    "card_note_scope": scope_val,
                    "benefits_md": (ben_in.value or "").strip(),
                    "active": existing.active if existing else True,
                }
                mods = [m.model_dump() for m in state["cs"].modifiers]
                if is_edit:
                    mods = [entry if m["id"] == existing.id else m for m in mods]
                else:
                    mods.append(entry)
                await _save({"modifiers": mods})
                notify_success(f"Saved modifier '{title}'")
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    def _track_treasure_card(card) -> None:
        """Open the Modifier editor pre-filled from a Draw Steel Treasure card (or edit existing)."""
        cs = state["cs"]
        title_low = str(getattr(card, "title", "") or "").strip().lower()
        existing = next((m for m in cs.modifiers if m.name.strip().lower() == title_low), None)
        if existing is not None:
            _open_modifier_editor(existing.id)
            return
        prefill = modifier_from_treasure_card(card, hero_level=int(getattr(cs, "level", 1) or 1))
        _open_modifier_editor(None, prefill=prefill)

    state["open_draw_steel_modifier_editor"] = _open_modifier_editor
    state["track_treasure_card_as_modifier"] = _track_treasure_card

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
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    ui.icon("shield", size="18px").classes("text-amber-400")
                    ui.label("Kits, Magic Items & Combat Modifiers").classes("text-base font-bold text-white")
                    if cs.hero_class.strip().lower() == "tactician" and bonuses.get("kit_count", 0) < 2:
                        ui.badge(
                            f"Field Arsenal: {bonuses.get('kit_count', 0)}/2 Kits",
                            color="amber-9",
                        ).classes("text-[10px]").tooltip(
                            "Click 'Add Kit' to equip a second Kit (Field Arsenal)."
                        )
                with ui.row().classes("items-center gap-1.5"):
                    ui.button("Add Kit", icon="auto_awesome", on_click=_open_kit_picker, color=None).props(
                        "unelevated dense no-caps size=sm"
                    ).classes("bg-amber-700 hover:bg-amber-600 text-white px-2.5")
                    ui.button(
                        "Add Modifier / Item",
                        icon="add",
                        on_click=lambda: _open_modifier_editor(None),
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-slate-200 border-slate-600 px-2.5")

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
                        ui.label(f"Stamina {bonuses['stamina_bonus']:+d}").classes("font-semibold text-emerald-300")
                    if bonuses.get("recoveries_bonus"):
                        ui.label(f"Recoveries {bonuses['recoveries_bonus']:+d}").classes("font-semibold text-sky-300")
                    if bonuses.get("recovery_value_bonus"):
                        ui.label(f"Recov Value {bonuses['recovery_value_bonus']:+d}").classes("font-semibold text-teal-300")
                    if bonuses["speed_bonus"]:
                        ui.label(f"Speed {bonuses['speed_bonus']:+d}").classes("font-semibold text-amber-300")
                    if bonuses["stability_bonus"]:
                        ui.label(f"Stability {bonuses['stability_bonus']:+d}").classes("font-semibold text-purple-300")
                    if bonuses["disengage_bonus"]:
                        ui.label(f"Disengage {bonuses['disengage_bonus']:+d}").classes("font-semibold text-cyan-300")
                    if bonuses["melee_distance_bonus"]:
                        ui.label(f"Melee Dist {bonuses['melee_distance_bonus']:+d}").classes("text-slate-300")
                    if bonuses["ranged_distance_bonus"]:
                        ui.label(f"Ranged Dist {bonuses['ranged_distance_bonus']:+d}").classes("text-slate-300")
                    if bonuses.get("ranged_ally_distance_bonus"):
                        ui.label(f"Ranged Ally Dist {bonuses['ranged_ally_distance_bonus']:+d}").classes("text-cyan-300")
                    if bonuses["area_bonus"]:
                        ui.label(f"Area {bonuses['area_bonus']:+d}").classes("text-slate-300")

            if not cs.modifiers:
                ui.label(
                    "No Kit or Modifier active. Click 'Add Kit' from the catalog (Tacticians can add 2 Kits) or 'Add Modifier / Item' for magic Treasures, Wards, or Enchantments."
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
                                ui.badge(
                                    mod.modifier_kind,
                                    color=_MODIFIER_KIND_COLORS.get(mod.modifier_kind, "amber-9"),
                                ).classes("text-[10px]")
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

                        stat_chips: list[str] = []
                        if mod.stamina_bonus:
                            stat_chips.append(f"Stamina {mod.stamina_bonus:+d}")
                        if mod.stamina_per_echelon:
                            stat_chips.append(f"Stamina {mod.stamina_per_echelon:+d}/ech")
                        if mod.recoveries_bonus:
                            stat_chips.append(f"Recoveries {mod.recoveries_bonus:+d}")
                        if mod.recovery_value_bonus:
                            stat_chips.append(f"Recov Val {mod.recovery_value_bonus:+d}")
                        if mod.melee_damage_bonus:
                            stat_chips.append(f"Melee {mod.melee_damage_bonus}")
                        if mod.ranged_damage_bonus:
                            stat_chips.append(f"Ranged {mod.ranged_damage_bonus}")
                        if mod.melee_distance_bonus:
                            stat_chips.append(f"Melee Dist {mod.melee_distance_bonus:+d}")
                        if mod.ranged_distance_bonus:
                            stat_chips.append(f"Ranged Dist {mod.ranged_distance_bonus:+d}")
                        if mod.ranged_ally_distance_bonus:
                            stat_chips.append(f"Ranged Ally Dist {mod.ranged_ally_distance_bonus:+d}")
                        if mod.speed_bonus:
                            stat_chips.append(f"Speed {mod.speed_bonus:+d}")
                        if mod.stability_bonus:
                            stat_chips.append(f"Stability {mod.stability_bonus:+d}")
                        if mod.disengage_bonus:
                            stat_chips.append(f"Disengage {mod.disengage_bonus:+d}")
                        if mod.area_bonus:
                            stat_chips.append(f"Area {mod.area_bonus:+d}")
                        if stat_chips:
                            with ui.row().classes("w-full gap-1.5 flex-wrap"):
                                for chip in stat_chips:
                                    ui.label(chip).classes(
                                        "text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-800/90 text-slate-200 border border-slate-700/70"
                                    )
                        if mod.card_note and mod.card_note_scope != "none":
                            scope_lbl = _CARD_NOTE_SCOPES.get(mod.card_note_scope, mod.card_note_scope)
                            with ui.row().classes("w-full items-center gap-1.5 text-[11px] text-indigo-200"):
                                ui.icon("auto_fix_high", size="13px").classes("text-indigo-300")
                                ui.label(f"On {scope_lbl}: {mod.card_note}")

                        if mod.benefits_md:
                            with ui.element("div").classes("text-xs text-slate-300"):
                                render_plain_markdown(mod.benefits_md)

    _section()
    return _section
