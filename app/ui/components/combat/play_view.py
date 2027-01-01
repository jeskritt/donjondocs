"""
AI Helper Docstring
Purpose: Play Mode view for the Combat Tracker. Renders a sticky turn/round control bar (Prev, Next Turn, Roll Init, Auto-expand active toggle, Hidden Waves reveal drawer) and streamlined single-line combatant rows (grouped inside squad cards for InitiativeGroups) with click-to-expand detail drawers, automatic Bloodied/Down health states, overflow-safe condition chips (+N more), clickable SRA2 wound boxes, Concentration toggle, inline notes, and new-tab stat-block/character links.
Interactions:
- `app.services.combat_engine`: `build_turn_slots`, `advance_turn`, `roll_initiatives`, `hp_status`, `sra2_wound_penalty`.
- `app.ui.components.combat.quick_modals`: Quick HP, Quick DV (SRA2), Quick Conditions, Stat Block Viewer, and full Edit dialogs.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from nicegui import ui
from nicegui.events import SortableEventArguments

from app.schemas.combat import CombatEncounterState, Combatant
from app.services.combat_conditions import is_daggerheart_style, is_draw_steel_style, is_sra2_style, show_dr_by_default
from app.ui.components.combat.daggerheart_play_view import render_daggerheart_play_view
from app.ui.components.combat.draw_steel_play_view import render_draw_steel_play_view
from app.ui.components.combat.sra2_play_view import render_sra2_play_view
from app.services.combat_engine import (
    TurnSlot,
    advance_turn,
    build_turn_slots,
    hp_status,
    reorder_turn_slots,
    roll_initiatives,
    sra2_wound_penalty,
)
from app.ui.components.combat.quick_modals import (
    open_combatant_editor_dialog,
    open_quick_conditions_dialog,
    open_quick_hp_dialog,
    open_quick_sra2_dv_dialog,
    open_stat_block_dialog,
)
from app.ui.components.combat.setup_view import render_source_link
from app.ui.components.sheet.reorder_ui import render_drag_handle
from app.ui.theme import DIALOG_CARD_STYLE, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]

_DISP_BORDER = {
    "friendly": "border-l-emerald-500",
    "neutral": "border-l-amber-400",
    "enemy": "border-l-rose-500",
}

MAX_INLINE_CONDITIONS = 2


def render_play_view(
    *,
    encounter_id: str,
    system_style: str,
    user,
    ui_state: dict,
    get_state: Callable[[], CombatEncounterState],
    save_state: SaveStateFn,
    refresh_view: Callable[[], None],
    on_switch_to_setup: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Render Play Mode: Turn control bar, hidden waves drawer, and streamlined turn list."""
    if is_daggerheart_style(system_style):
        render_daggerheart_play_view(
            encounter_id=encounter_id,
            system_style=system_style,
            user=user,
            ui_state=ui_state,
            get_state=get_state,
            save_state=save_state,
            on_switch_to_setup=on_switch_to_setup,
        )
        return

    if is_draw_steel_style(system_style):
        render_draw_steel_play_view(
            encounter_id=encounter_id,
            system_style=system_style,
            user=user,
            ui_state=ui_state,
            get_state=get_state,
            save_state=save_state,
            on_switch_to_setup=on_switch_to_setup,
        )
        return

    if is_sra2_style(system_style):
        render_sra2_play_view(
            encounter_id=encounter_id,
            system_style=system_style,
            user=user,
            ui_state=ui_state,
            get_state=get_state,
            save_state=save_state,
            refresh_view=refresh_view,
            on_switch_to_setup=on_switch_to_setup,
        )
        return

    state = get_state()
    sra2_mode = is_sra2_style(system_style)
    show_dr = show_dr_by_default(system_style) or any(c.dr > 0 for c in state.combatants)
    die_sides = 6 if sra2_mode else 20

    slots = build_turn_slots(state, include_hidden=False)
    hidden_combatants = [c for c in state.combatants if not c.visible]
    expanded_ids: set[str] = ui_state.setdefault("play_expanded_ids", set())

    # Synchronize auto-expand when active_slot_id changes.
    last_active_slot = ui_state.get("last_active_slot_id")
    if state.auto_expand_active and state.active_slot_id != last_active_slot:
        ui_state["last_active_slot_id"] = state.active_slot_id
        expanded_ids.clear()
        if state.active_slot_id:
            active_slot_obj = next((s for s in slots if s.slot_id == state.active_slot_id), None)
            if active_slot_obj is not None:
                for m in active_slot_obj.members:
                    expanded_ids.add(m.id)

    active_slot = next((s for s in slots if s.slot_id == state.active_slot_id), None)

    async def _step_turn(delta: int) -> None:
        live = get_state()
        next_state, notices = advance_turn(live, delta=delta)
        await save_state(next_state)
        for msg in notices:
            ui.notify(msg, type="info", position="top", timeout=5000, close_button=True)

    async def _reset_round() -> None:
        live = get_state().model_copy(deep=True)
        live.round = 1
        live.active_slot_id = None
        ui_state["last_active_slot_id"] = None
        expanded_ids.clear()
        await save_state(live)

    async def _roll_missing() -> None:
        live = get_state()
        await save_state(roll_initiatives(live, reroll_all=False, die_sides=die_sides, include_hidden=False))
        notify_success("Rolled missing initiatives")

    async def _execute_roll_all(reset_active: bool) -> None:
        live = get_state()
        rolled = roll_initiatives(live, reroll_all=True, die_sides=die_sides, include_hidden=False)
        if reset_active:
            rolled = rolled.model_copy(update={"active_slot_id": None})
            ui_state["last_active_slot_id"] = None
            expanded_ids.clear()
        await save_state(rolled)
        notify_success("Rerolled initiative for all visible combatants")

    async def _on_roll_all_clicked() -> None:
        live = get_state()
        live_slots = build_turn_slots(live, include_hidden=False)
        combat_underway = (
            live.active_slot_id is not None
            or live.round > 1
            or any(s.initiative is not None for s in live_slots)
        )
        if not combat_underway:
            await _execute_roll_all(reset_active=False)
            return

        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-96").style(DIALOG_CARD_STYLE):
            with ui.row().classes("items-center gap-2 mb-1"):
                ui.icon("warning_amber", size="sm").classes("text-amber-400")
                ui.label("Reroll Initiative for All?").classes("text-lg font-bold text-white")
            ui.label(
                "Combat is already underway. Rerolling will replace existing initiative rolls "
                "and tie-breaker order for all visible combatants and groups."
            ).classes("text-xs text-gray-300")
            reset_turn_cb = ui.checkbox(
                "Reset active turn to top of new order",
                value=True,
            ).props("dense").classes("mt-2 text-xs text-gray-200")

            async def _confirm():
                reset_flag = bool(reset_turn_cb.value)
                dlg.close()
                await _execute_roll_all(reset_active=reset_flag)

            with ui.row().classes("w-full justify-end gap-2 mt-4"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Reroll All", icon="casino", on_click=_confirm).props("unelevated color=amber-9")
        dlg.open()

    async def _toggle_auto_expand(val: bool) -> None:
        live = get_state().model_copy(deep=True)
        live.auto_expand_active = val
        await save_state(live)

    async def _set_visible(cid: str, visible: bool) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.visible = visible
        await save_state(live)

    async def _reveal_all_hidden() -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            c.visible = True
        await save_state(live)
        notify_success("All hidden wave combatants revealed")

    async def _toggle_concentrating(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.concentrating = not c.concentrating
        await save_state(live)

    async def _save_note(cid: str, note_text: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                if c.notes == note_text:
                    return
                c.notes = note_text[:2000]
        await save_state(live)

    async def _toggle_sra2_box(cid: str, kind: str, idx: int | None = None) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id != cid:
                continue
            if kind == "light" and idx is not None and 0 <= idx < len(c.sra2.light):
                c.sra2.light[idx] = not c.sra2.light[idx]
            elif kind == "serious" and idx is not None and 0 <= idx < len(c.sra2.serious):
                c.sra2.serious[idx] = not c.sra2.serious[idx]
            elif kind == "incap":
                c.sra2.incapacitated = not c.sra2.incapacitated
            elif kind == "stim":
                c.sra2.stim_patch_active = not c.sra2.stim_patch_active
        await save_state(live)

    def _open_inline_init_dialog(slot: TurnSlot) -> None:
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
            ui.label(f"Initiative — {slot.name}").classes("text-base font-bold text-white mb-2")
            init_in = ui.number(
                "Initiative",
                value=slot.initiative,
                step=1,
            ).props("dense outlined autofocus").classes("w-full")
            tb_in = ui.number(
                "Tie-breaker (higher acts first)",
                value=slot.tie_breaker,
                min=-999,
                max=999,
                step=1,
            ).props("dense outlined").classes("w-full mt-2")

            async def _apply():
                val = int(init_in.value) if init_in.value not in (None, "") else None
                raw_tb = int(tb_in.value) if tb_in.value not in (None, "") else 0
                # If initiative changed and tie-breaker wasn't explicitly edited, reset stale tie-breaker to 0.
                new_tb = 0 if (val != slot.initiative and raw_tb == slot.tie_breaker) else max(-999, min(999, raw_tb))
                live = get_state().model_copy(deep=True)
                if slot.is_group:
                    for g in live.init_groups:
                        if g.id == slot.slot_id:
                            g.initiative = val
                            g.tie_breaker = new_tb
                    for c in live.combatants:
                        if c.group_id == slot.slot_id:
                            c.initiative = val
                else:
                    for c in live.combatants:
                        if c.id == slot.slot_id:
                            c.initiative = val
                            c.tie_breaker = new_tb
                await save_state(live)
                dlg.close()

            init_in.on("keydown.enter", _apply)
            tb_in.on("keydown.enter", _apply)
            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Set", on_click=_apply).props("unelevated color=primary")
        dlg.open()

    def _open_waves_dialog() -> None:
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label(f"Hidden / Reserve Waves ({len(hidden_combatants)})").classes("text-lg font-bold text-white")
                if hidden_combatants:
                    async def _show_all():
                        await _reveal_all_hidden()
                        dlg.close()

                    ui.button("Reveal All", icon="visibility", on_click=_show_all, color=None).props(
                        "flat dense no-caps"
                    ).classes("text-cyan-300 text-xs")

            if not hidden_combatants:
                ui.label("No hidden wave combatants.").classes("text-xs text-gray-500 italic py-2")
            else:
                with ui.column().classes("w-full gap-1.5"):
                    for hc in hidden_combatants:
                        with ui.row().classes(
                            "w-full items-center justify-between bg-slate-900/70 border border-gray-800 rounded px-2 py-1"
                        ):
                            with ui.row().classes("items-center gap-2"):
                                ui.label(hc.name).classes("text-sm text-white font-medium")
                                if not sra2_mode:
                                    ui.label(f"HP {hc.hp_current}/{hc.hp_max} · AC {hc.ac}").classes(
                                        "text-xs text-gray-400 font-mono"
                                    )

                            async def _reveal_one(cid=hc.id):
                                await _set_visible(cid, True)
                                dlg.close()

                            ui.button("Reveal", icon="visibility", on_click=_reveal_one).props(
                                "unelevated dense size=sm color=primary"
                            )

            with ui.row().classes("w-full justify-end mt-3"):
                ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
        dlg.open()

    # --- Sticky Turn Control Bar ---
    with ui.card().classes("w-full p-3 mb-3 border border-indigo-900/60 bg-slate-900/80"):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
            with ui.row().classes("items-center gap-3 flex-wrap"):
                ui.badge(f"Round {state.round}", color="indigo-8").classes("text-sm font-bold px-2.5 py-1")
                if active_slot is not None:
                    ui.label(f"Active: {active_slot.name}").classes("text-sm font-semibold text-indigo-200")
                else:
                    ui.label("Ready — click Next Turn to start").classes("text-xs text-gray-400 italic")

            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                ui.button("Prev", icon="skip_previous", on_click=lambda: _step_turn(-1), color=None).props(
                    "outline dense"
                ).classes("text-slate-300")
                ui.button("Next Turn", icon="skip_next", on_click=lambda: _step_turn(1)).props(
                    "unelevated dense color=primary"
                )
                ui.button("Roll Missing", icon="casino", on_click=_roll_missing, color=None).props(
                    "flat dense"
                ).classes("text-amber-300 text-xs")
                ui.button("Roll All", icon="refresh", on_click=_on_roll_all_clicked, color=None).props(
                    "flat dense"
                ).classes("text-slate-300 text-xs").tooltip(
                    "Reroll initiative for all visible combatants (confirms if combat is underway)"
                )
                ui.button("Reset", icon="restart_alt", on_click=_reset_round, color=None).props(
                    "flat dense"
                ).classes("text-slate-400 text-xs").tooltip("Reset to Round 1")

                if hidden_combatants:
                    ui.button(
                        f"Waves ({len(hidden_combatants)})",
                        icon="visibility_off",
                        on_click=_open_waves_dialog,
                        color=None,
                    ).props("outline dense no-caps").classes("text-cyan-300 text-xs").tooltip(
                        "Reveal hidden reserve combatants into the fight"
                    )

                ui.switch(
                    "Auto-expand",
                    value=state.auto_expand_active,
                    on_change=lambda e: _toggle_auto_expand(bool(e.value)),
                ).props("dense").classes("text-xs text-gray-300 ml-1").tooltip(
                    "Automatically expand the active turn's detail drawer"
                )

    if not slots:
        with ui.card().classes("w-full p-8 text-center"):
            ui.label("No visible combatants in Play Mode.").classes("text-base font-semibold text-slate-200")
            if hidden_combatants:
                ui.label(
                    f"{len(hidden_combatants)} hidden wave combatant(s) waiting — click 'Waves' above to reveal them."
                ).classes("text-xs text-cyan-300 mt-1")
            else:
                ui.label("Switch to Setup Mode to add combatants.").classes("text-xs text-gray-400 mt-1")
                if on_switch_to_setup is not None:
                    ui.button(
                        "Switch to Setup Mode",
                        icon="tune",
                        on_click=on_switch_to_setup,
                    ).props("unelevated dense color=primary").classes("mt-3")
        return

    # Identify ties (2+ visible slots sharing an initiative) so we can show #1, #2, … order chips.
    init_counts: dict[int, int] = {}
    for s in slots:
        if s.initiative is not None:
            init_counts[s.initiative] = init_counts.get(s.initiative, 0) + 1
    tie_rank_by_slot: dict[str, int] = {}
    tie_seen: dict[int, int] = {}
    for s in slots:
        if s.initiative is not None and init_counts.get(s.initiative, 0) >= 2:
            tie_seen[s.initiative] = tie_seen.get(s.initiative, 0) + 1
            tie_rank_by_slot[s.slot_id] = tie_seen[s.initiative]

    can_drag_turns = len(slots) >= 2

    # --- Render One Streamlined Combatant Row (+ Click-to-Expand Drawer) ---
    def _render_combatant_row(c: Combatant, *, slot: TurnSlot, is_active: bool, in_group: bool):
        is_expanded = c.id in expanded_ids
        border_cls = _DISP_BORDER.get(c.disposition, "border-l-rose-500")
        status_5e = hp_status(c) if not sra2_mode else "healthy"
        is_down = (status_5e == "down") or (sra2_mode and c.sra2.incapacitated)

        def _toggle_expand():
            if c.id in expanded_ids:
                expanded_ids.discard(c.id)
            else:
                expanded_ids.add(c.id)
            refresh_view()

        row_bg = "bg-indigo-950/40" if (is_active and not in_group) else "bg-slate-900/75"
        ring_cls = " ring-2 ring-indigo-400" if (is_active and not in_group) else ""
        down_cls = " opacity-60" if is_down else ""

        with ui.column().classes(
            f"w-full gap-0 rounded border border-gray-800 border-l-4 {border_cls} {row_bg}{ring_cls}{down_cls}"
        ) as row_container:
            # Compact single-line header row (click background to expand/collapse)
            with ui.row().classes(
                "w-full items-center justify-between gap-2 px-2.5 py-1.5 cursor-pointer flex-wrap"
            ).on("click", _toggle_expand):
                # Left cluster: Drag handle + Init + Tie rank + Name + Source Link + Keep + Concentration
                with ui.row().classes("items-center gap-2 flex-1 min-w-[180px] flex-wrap"):
                    if not in_group:
                        if can_drag_turns:
                            render_drag_handle(
                                handle_class="turn-drag-handle",
                                tooltip="Drag to reorder turn order (preserves ties or delays/readies)",
                            )
                        init_txt = str(slot.initiative) if slot.initiative is not None else "—"
                        ui.button(
                            init_txt,
                            on_click=lambda s=slot: _open_inline_init_dialog(s),
                            color="indigo-9" if is_active else "grey-9",
                        ).props("unelevated dense size=sm").classes(
                            "font-mono font-bold min-w-[34px] text-xs"
                        ).on("click.stop", lambda: None).tooltip("Click to edit initiative & tie-breaker")
                        if slot.slot_id in tie_rank_by_slot:
                            rank = tie_rank_by_slot[slot.slot_id]
                            ui.badge(f"#{rank}", color="blue-grey-4").props("outline").classes(
                                "text-[10px] font-mono text-slate-300"
                            ).tooltip(f"Tied at Init {slot.initiative} — acts #{rank} (drag grip to reorder)")
                    if is_active and not in_group:
                        ui.badge("TURN", color="indigo").classes("text-[10px] font-bold")

                    name_cls = "text-sm font-bold " + ("line-through text-gray-400" if is_down else "text-white")
                    ui.label(c.name).classes(name_cls)

                    with ui.row().classes("items-center gap-0.5 no-wrap").on("click.stop", lambda: None):
                        render_source_link(c, encounter_id, system_style, user)
                        if c.keep:
                            ui.icon("push_pin", size="xs").classes("text-amber-400").tooltip("Keep (PC / Party NPC)")

                        # Concentration / Sustaining toggle pill
                        conc_lbl = "S" if sra2_mode else "C"
                        conc_tip = (
                            "Sustaining spell (click to toggle)"
                            if sra2_mode
                            else "Concentrating (click to toggle; damage triggers DC check)"
                        )
                        if c.concentrating:
                            ui.button(
                                conc_lbl,
                                on_click=lambda cid=c.id: _toggle_concentrating(cid),
                                color="purple-8",
                            ).props("unelevated dense size=xs").classes("text-[10px] font-bold px-1.5").tooltip(conc_tip)

                # Middle cluster: Health & Defenses (system-aware)
                with ui.row().classes("items-center gap-2 no-wrap").on("click.stop", lambda: None):
                    if sra2_mode:
                        w = c.sra2
                        ui.badge(f"Arm {w.armor}", color="cyan-9").classes("text-xs font-mono")
                        with ui.row().classes("items-center gap-1 no-wrap"):
                            ui.label("L").classes("text-[11px] text-amber-300 font-bold")
                            for l_idx, l_val in enumerate(w.light):
                                ui.checkbox(
                                    value=l_val,
                                    on_change=lambda _, cid=c.id, i=l_idx: _toggle_sra2_box(cid, "light", i),
                                ).props("dense color=amber").tooltip("Light wound (-1)")
                            ui.label("S").classes("text-[11px] text-orange-400 font-bold ml-1")
                            for s_idx, s_val in enumerate(w.serious):
                                ui.checkbox(
                                    value=s_val,
                                    on_change=lambda _, cid=c.id, i=s_idx: _toggle_sra2_box(cid, "serious", i),
                                ).props("dense color=deep-orange").tooltip("Serious wound (-2)")
                            ui.label("I").classes("text-[11px] text-red-400 font-bold ml-1")
                            ui.checkbox(
                                value=w.incapacitated,
                                on_change=lambda _, cid=c.id: _toggle_sra2_box(cid, "incap"),
                            ).props("dense color=red").tooltip("Incapacitated")
                        _pen, pen_lbl = sra2_wound_penalty(w)
                        if pen_lbl:
                            pen_col = "red-9" if pen_lbl == "Incap" else ("teal-9" if pen_lbl == "Stim" else "amber-9")
                            ui.badge(pen_lbl, color=pen_col).classes("text-[10px] font-mono")
                        ui.button(
                            "DV",
                            on_click=lambda cid=c.id: open_quick_sra2_dv_dialog(get_state, cid, save_state),
                            color="red-10",
                        ).props("outline dense size=xs no-caps").classes("text-xs px-1.5").tooltip(
                            "Apply incoming DV against wound thresholds"
                        )
                    else:
                        ui.badge(f"AC {c.ac}", color="indigo-9").classes("text-xs font-mono")
                        if show_dr and c.dr > 0:
                            ui.badge(f"DR {c.dr}", color="lime-9").classes("text-xs font-mono")

                        hp_color = (
                            "grey-8"
                            if status_5e == "down"
                            else ("deep-orange-9" if status_5e == "bloodied" else "green-9")
                        )
                        hp_label = f"{c.hp_current}/{c.hp_max}" + (f" +{c.hp_temp}" if c.hp_temp > 0 else "")
                        ui.button(
                            hp_label,
                            on_click=lambda cid=c.id: open_quick_hp_dialog(get_state, cid, save_state),
                            color=hp_color,
                        ).props("unelevated dense no-caps size=sm").classes(
                            "font-mono font-bold text-xs px-2"
                        ).tooltip("Click to apply Damage, Healing, or Temp HP")

                        if status_5e == "bloodied":
                            ui.badge("Bloodied", color="red-9").props("outline").classes("text-[10px] font-semibold")
                        elif status_5e == "down":
                            ui.badge("Down", color="grey-8").classes("text-[10px] font-semibold")

                # Right cluster: Overflow-safe Conditions + `+ Cond` + Expand Chevron
                with ui.row().classes("items-center gap-1 flex-wrap").on("click.stop", lambda: None):
                    visible_conds = c.conditions[:MAX_INLINE_CONDITIONS]
                    overflow_conds = c.conditions[MAX_INLINE_CONDITIONS:]

                    for cond in visible_conds:
                        dur = f" {cond.rounds_remaining}r" if cond.rounds_remaining is not None else ""
                        chip = ui.badge(f"{cond.name}{dur}", color="amber-9").classes(
                            "text-[11px] cursor-pointer"
                        )
                        chip.on(
                            "click",
                            lambda _, cid=c.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                        )
                        if cond.note:
                            chip.tooltip(cond.note)

                    if overflow_conds:
                        all_summary = ", ".join(
                            f"{x.name} ({x.rounds_remaining}r)" if x.rounds_remaining is not None else x.name
                            for x in c.conditions
                        )
                        more_badge = ui.badge(f"+{len(overflow_conds)} more", color="amber-10").props(
                            "outline"
                        ).classes("text-[11px] cursor-pointer")
                        more_badge.tooltip(f"All conditions: {all_summary}")
                        more_badge.on("click", lambda _: _toggle_expand())

                    ui.button(
                        "+ Cond",
                        on_click=lambda cid=c.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                        color=None,
                    ).props("flat dense no-caps size=xs").classes("text-amber-300 text-xs")

                    ui.button(
                        icon="expand_less" if is_expanded else "expand_more",
                        on_click=_toggle_expand,
                        color=None,
                    ).props("flat round dense size=xs").classes("text-slate-400").tooltip(
                        "Collapse details" if is_expanded else "Expand details"
                    )

            # Click-to-Expand (and Auto-Expand on Active Turn) Detail Drawer
            if is_expanded:
                ui.separator().classes("opacity-40")
                with ui.column().classes("w-full px-3 py-2 gap-2 bg-slate-950/40"):
                    # Full active conditions list (especially useful when > 2 conditions)
                    if c.conditions:
                        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                            ui.label("Conditions:").classes("text-xs text-gray-500 font-semibold")
                            for cond in c.conditions:
                                bits = [cond.name]
                                if cond.rounds_remaining is not None:
                                    bits.append(f"{cond.rounds_remaining}r · {cond.tick_on}")
                                if cond.note:
                                    bits.append(cond.note)
                                b = ui.badge(" — ".join(bits), color="amber-9").classes("text-[11px] cursor-pointer")
                                b.on(
                                    "click",
                                    lambda _, cid=c.id: open_quick_conditions_dialog(
                                        get_state, cid, system_style, save_state
                                    ),
                                )

                    # System-specific details (SRA2 Thresholds & Stim Patch OR 5e Damage/Condition Modifiers)
                    if sra2_mode:
                        with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                            ui.badge(
                                f"Physical L/S/I: {' / '.join(str(x) for x in c.sra2.phys_thresholds)}",
                                color="red-9",
                            ).props("outline").classes("text-xs font-mono")
                            ui.badge(
                                f"Mental L/S/I: {' / '.join(str(x) for x in c.sra2.mental_thresholds)}",
                                color="purple-9",
                            ).props("outline").classes("text-xs font-mono")
                            ui.checkbox(
                                "Stim Patch (ignore wound penalties)",
                                value=c.sra2.stim_patch_active,
                                on_change=lambda _, cid=c.id: _toggle_sra2_box(cid, "stim"),
                            ).props("dense color=teal").classes("text-xs text-teal-300")

                    mod_rows = [
                        ("Vulnerabilities", c.vulnerabilities, "red-9"),
                        ("Resistances", c.resistances, "blue-9"),
                        ("Immunities", c.immunities, "purple-9"),
                        ("Condition Immunities", c.condition_immunities, "grey-8"),
                    ]
                    present_mods = [(lbl, val, col) for lbl, val, col in mod_rows if val]
                    if present_mods:
                        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                            for lbl, val, col in present_mods:
                                ui.badge(f"{lbl}: {val}", color=col).props("outline").classes("text-xs")

                    # Inline notes + quick actions row
                    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                        note_in = ui.input(
                            value=c.notes,
                            placeholder="Combat notes (tactics, spell DC, targets…)",
                        ).props("dense outlined").classes("flex-1 min-w-[200px] text-xs")
                        note_in.on("blur", lambda _, ni=note_in, cid=c.id: _save_note(cid, ni.value or ""))
                        note_in.on("keydown.enter", lambda _, ni=note_in, cid=c.id: _save_note(cid, ni.value or ""))

                        ui.button(
                            "Sustaining" if sra2_mode else "Concentrating",
                            icon="psychology",
                            on_click=lambda cid=c.id: _toggle_concentrating(cid),
                            color="purple-8" if c.concentrating else None,
                        ).props(
                            ("unelevated" if c.concentrating else "outline") + " dense no-caps size=xs"
                        ).classes("text-xs" + ("" if c.concentrating else " text-purple-300"))

                        ui.button(
                            "Edit",
                            icon="edit",
                            on_click=lambda cid=c.id: open_combatant_editor_dialog(
                                get_state, system_style, save_state, editing_id=cid
                            ),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-indigo-300 text-xs")

                        ui.button(
                            "Hide",
                            icon="visibility_off",
                            on_click=lambda cid=c.id: _set_visible(cid, False),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-slate-400 text-xs").tooltip(
                            "Move back to Hidden / Reserve Waves"
                        )
        return row_container

    # --- Render All Visible Turn Slots (Sortable via drag-and-drop) ---
    slot_id_by_el_id: dict[int, str] = {}
    with ui.column().classes("w-full gap-2") as turn_list_col:
        for slot in slots:
            is_active = slot.slot_id == state.active_slot_id
            if slot.is_group:
                ring_cls = "ring-2 ring-indigo-400 bg-indigo-950/30" if is_active else "bg-slate-900/40"
                with ui.card().classes(f"w-full p-2.5 border border-cyan-900/70 {ring_cls}") as grp_card:
                    slot_id_by_el_id[grp_card.id] = slot.slot_id
                    with ui.row().classes("w-full items-center justify-between gap-2 mb-1.5"):
                        with ui.row().classes("items-center gap-2"):
                            if can_drag_turns:
                                render_drag_handle(
                                    handle_class="turn-drag-handle",
                                    tooltip="Drag to reorder turn order (preserves ties or delays/readies)",
                                )
                            init_txt = str(slot.initiative) if slot.initiative is not None else "—"
                            ui.button(
                                init_txt,
                                on_click=lambda s=slot: _open_inline_init_dialog(s),
                                color="indigo-8" if is_active else "cyan-9",
                            ).props("unelevated dense size=sm").classes(
                                "font-mono font-bold min-w-[34px] text-xs"
                            ).tooltip("Click to edit group initiative & tie-breaker")
                            if slot.slot_id in tie_rank_by_slot:
                                rank = tie_rank_by_slot[slot.slot_id]
                                ui.badge(f"#{rank}", color="blue-grey-4").props("outline").classes(
                                    "text-[10px] font-mono text-slate-300"
                                ).tooltip(f"Tied at Init {slot.initiative} — acts #{rank} (drag grip to reorder)")
                            ui.icon("workspaces", size="xs").classes("text-cyan-400")
                            ui.label(slot.name).classes("text-sm font-bold text-white")
                            ui.badge(f"{len(slot.members)} in group", color="cyan-9").props("outline").classes("text-[10px]")
                            if is_active:
                                ui.badge("ACTIVE GROUP", color="indigo").classes("text-[10px] font-bold")
                    with ui.column().classes("w-full gap-1.5 pl-2"):
                        for member in slot.members:
                            _render_combatant_row(member, slot=slot, is_active=is_active, in_group=True)
            else:
                solo_el = _render_combatant_row(slot.members[0], slot=slot, is_active=is_active, in_group=False)
                slot_id_by_el_id[solo_el.id] = slot.slot_id

    if can_drag_turns:
        async def _on_turn_drag(e: SortableEventArguments) -> None:
            if e.old_index == e.new_index:
                return
            moved_sid = slot_id_by_el_id.get(e.item.id)
            if not moved_sid:
                return
            new_order = [
                slot_id_by_el_id[ch.id]
                for ch in e.target.default_slot.children
                if ch.id in slot_id_by_el_id
            ]
            if not new_order:
                return
            updated, notice = reorder_turn_slots(get_state(), new_order, moved_sid)
            await save_state(updated)
            if notice:
                notify_success(notice)

        turn_list_col.make_sortable(
            handle=".turn-drag-handle",
            animation=0.15,
            on_end=_on_turn_drag,
        )
