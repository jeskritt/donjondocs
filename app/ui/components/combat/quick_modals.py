"""
AI Helper Docstring
Purpose: Quick-action dialogs for the Combat Tracker: Quick HP/Damage/Heal/Temp HP modal (5e-family), Quick DV modal (Shadowrun: Anarchy 2.0), Quick Conditions modal (system-aware toggle grid + active condition rows with duration steppers and trash-can delete), in-page Stat Block viewer modal, and full Add/Edit Combatant dialog.
Interactions:
- `app.services.combat_engine`: `apply_hp_delta`, `apply_sra2_damage`, `sra2_wound_penalty`.
- `app.services.combat_conditions`: `conditions_for_style`, `is_sra2_style`.
- `app.services.creature_service.create_creature`: powers "Copy to Creature Catalog" from System Stat Block viewer.
"""

from __future__ import annotations

import uuid
from typing import Awaitable, Callable

from nicegui import ui

from app.schemas.combat import (
    ActiveCondition,
    CombatEncounterState,
    Combatant,
    DaggerheartCombatantState,
    DrawSteelCombatantState,
    Sra2CombatWounds,
)
from app.schemas.creature import CreatureCreate
from app.services.combat_conditions import (
    conditions_for_style,
    is_daggerheart_style,
    is_draw_steel_style,
    is_sra2_style,
)
from app.services.combat_difficulty import (
    CR_OPTIONS,
    MONSTER_ROLE_OPTIONS,
    is_shadowdark_style,
    normalize_cr,
    supports_difficulty_calculator,
)
from app.services.combat_engine import (
    adjust_daggerheart_stress,
    apply_daggerheart_damage,
    apply_draw_steel_stamina,
    apply_hp_delta,
    apply_sra2_damage,
    minions_alive_count,
)
from app.services.creature_parser import parse_stat_block
from app.services.creature_service import create_creature
from app.services.session import service_session
from app.ui.async_helpers import single_flight
from app.ui.components.sheet.helpers import render_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]


def _find_combatant(state: CombatEncounterState, cid: str) -> Combatant | None:
    return next((c for c in state.combatants if c.id == cid), None)


def _replace_combatant(state: CombatEncounterState, updated: Combatant) -> CombatEncounterState:
    out = state.model_copy(deep=True)
    out.combatants = [updated if c.id == updated.id else c for c in out.combatants]
    return out


def _create_modal_dialog() -> ui.dialog:
    """Mount a dialog directly on `client.content` so parent `@ui.refreshable` redraws never detach it."""
    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    return dlg


def open_quick_hp_dialog(
    get_state: Callable[[], CombatEncounterState],
    combatant_id: str,
    save_state: SaveStateFn,
) -> None:
    """Fast HP/Damage/Heal/Temp HP editor for 5e-family combatants."""
    cur = _find_combatant(get_state(), combatant_id)
    if cur is None:
        return

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(f"HP — {cur.name}").classes("text-lg font-bold text-white")
            hp_txt = f"{cur.hp_current} / {cur.hp_max}" + (f" (+{cur.hp_temp} temp)" if cur.hp_temp > 0 else "")
            ui.badge(hp_txt, color="indigo-9").classes("font-mono text-xs")

        # Surface resistances/vulnerabilities/immunities/DR right where damage is applied.
        mod_bits = []
        if cur.dr > 0:
            mod_bits.append(("DR", str(cur.dr), "lime-9"))
        if cur.vulnerabilities:
            mod_bits.append(("Vuln", cur.vulnerabilities, "red-9"))
        if cur.resistances:
            mod_bits.append(("Res", cur.resistances, "blue-9"))
        if cur.immunities:
            mod_bits.append(("Imm", cur.immunities, "purple-9"))
        if mod_bits:
            with ui.row().classes("w-full flex-wrap gap-1 mt-1"):
                for lbl, val, col in mod_bits:
                    ui.badge(f"{lbl}: {val}", color=col).props("outline").classes("text-[11px]")

        amt_in = ui.number(
            label="Amount",
            value=None,
            min=0,
            step=1,
            placeholder="Enter damage or healing…",
        ).props("dense outlined autofocus").classes("w-full mt-2")

        mod_toggle = ui.toggle(
            options={"normal": "Normal", "half": "Half (Res)", "double": "Double (Vuln)"},
            value="normal",
        ).props("dense unelevated size=sm").classes("w-full mt-1")

        dr_box = None
        if cur.dr > 0:
            dr_box = ui.checkbox(f"Subtract DR ({cur.dr})", value=True).props("dense").classes("text-xs text-lime-300")

        async def _apply(mode: str):
            val = int(amt_in.value or 0)
            live_state = get_state()
            live_c = _find_combatant(live_state, combatant_id)
            if live_c is None:
                dlg.close()
                return
            updated_c, conc_dc = apply_hp_delta(
                live_c,
                val,
                mode=mode,  # type: ignore[arg-type]
                modifier=mod_toggle.value or "normal",  # type: ignore[arg-type]
                apply_dr=bool(dr_box.value) if dr_box is not None else False,
            )
            await save_state(_replace_combatant(live_state, updated_c))
            if conc_dc is not None:
                ui.notify(
                    f"{updated_c.name} took damage while Concentrating — Concentration check DC {conc_dc}",
                    type="warning",
                    position="top",
                    timeout=6000,
                    close_button=True,
                )
            dlg.close()

        amt_in.on("keydown.enter", lambda: _apply("damage"))

        with ui.row().classes("w-full gap-2 mt-3"):
            ui.button("Damage", icon="local_fire_department", on_click=lambda: _apply("damage")).props(
                "unelevated color=negative"
            ).classes("flex-1")
            ui.button("Heal", icon="favorite", on_click=lambda: _apply("heal")).props(
                "unelevated color=positive"
            ).classes("flex-1")
            ui.button("Set Temp", icon="shield", on_click=lambda: _apply("temp")).props(
                "unelevated color=cyan-8"
            ).classes("flex-1")

        ui.separator().classes("my-3")
        with ui.row().classes("w-full items-center gap-2"):
            cur_set = ui.number("Current", value=cur.hp_current, min=0, step=1).props("dense outlined").classes("flex-1")
            max_set = ui.number("Max", value=cur.hp_max, min=0, step=1).props("dense outlined").classes("flex-1")

            async def _set_exact():
                live_state = get_state()
                live_c = _find_combatant(live_state, combatant_id)
                if live_c is None:
                    dlg.close()
                    return
                new_max = max(0, int(max_set.value or 0))
                new_cur = max(0, int(cur_set.value or 0))
                updated_c = live_c.model_copy(update={"hp_max": new_max, "hp_current": new_cur})
                await save_state(_replace_combatant(live_state, updated_c))
                dlg.close()

            ui.button("Set", on_click=_set_exact).props("flat dense color=primary")

        with ui.row().classes("w-full justify-between items-center mt-2"):
            async def _full_heal():
                live_state = get_state()
                live_c = _find_combatant(live_state, combatant_id)
                if live_c is None:
                    dlg.close()
                    return
                updated_c = live_c.model_copy(update={"hp_current": live_c.hp_max})
                await save_state(_replace_combatant(live_state, updated_c))
                dlg.close()

            ui.button("Full Heal", icon="healing", on_click=_full_heal, color=None).props("flat dense").classes(
                "text-emerald-400 text-xs"
            )
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
    dlg.open()


def open_quick_sra2_dv_dialog(
    get_state: Callable[[], CombatEncounterState],
    combatant_id: str,
    save_state: SaveStateFn,
    *,
    is_active_narration: bool = False,
) -> None:
    """Quick incoming-DV damage calculator for Shadowrun: Anarchy 2.0 combatants (strict DV > threshold, p. 68)."""
    cur = _find_combatant(get_state(), combatant_id)
    if cur is None:
        return
    w = cur.sra2

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        ui.label(f"Apply Damage (DV) — {cur.name}").classes("text-lg font-bold text-white")
        with ui.row().classes("w-full flex-wrap gap-2 mt-1"):
            ui.badge(f"Armor {w.armor}", color="cyan-9").classes("text-xs font-mono")
            ui.badge(
                f"Phys DV > {' / '.join(str(x) for x in w.phys_thresholds)}",
                color="red-4",
            ).props("outline").classes("text-xs font-mono bg-red-950/40")
            ui.badge(
                f"Mental DV > {' / '.join(str(x) for x in w.mental_thresholds)}",
                color="purple-3",
            ).props("outline").classes("text-xs font-mono bg-purple-950/40")
        ui.label(
            "SRA2 p. 68: DV ≤ Light = no wound · DV > Light = Light wound (Disadvantage until end of next narration) · DV > Serious = Serious · DV > Incap = Incapacitated."
        ).classes("text-[11px] text-gray-400 mt-1")
        if cur.immunities:
            ui.badge(f"Imm: {cur.immunities}", color="purple-9").classes("text-[11px] mt-1")

        track_toggle = ui.toggle(
            options={"physical": "Physical", "mental": "Mental / Biofeedback"},
            value="physical",
        ).props("dense unelevated size=sm").classes("w-full mt-2")

        dv_in = ui.number(
            label="Incoming DV",
            value=None,
            min=0,
            step=1,
            placeholder="Weapon DV + Net Hits…",
        ).props("dense outlined autofocus").classes("w-full mt-2")

        async def _apply_dv():
            dv = max(0, int(dv_in.value or 0))
            live_state = get_state()
            live_c = _find_combatant(live_state, combatant_id)
            if live_c is None:
                dlg.close()
                return
            new_w, outcome = apply_sra2_damage(
                live_c.sra2,
                dv,
                track=track_toggle.value or "physical",  # type: ignore[arg-type]
                is_active_narration=is_active_narration,
            )
            updated_c = live_c.model_copy(update={"sra2": new_w})
            await save_state(_replace_combatant(live_state, updated_c))
            notify_success(f"{live_c.name}: {outcome}")
            dlg.close()

        dv_in.on("keydown.enter", _apply_dv)

        with ui.row().classes("w-full justify-between items-center mt-3"):
            async def _clear_wounds():
                live_state = get_state()
                live_c = _find_combatant(live_state, combatant_id)
                if live_c is None:
                    dlg.close()
                    return
                cleared = live_c.sra2.model_copy(
                    update={
                        "light": [False] * len(live_c.sra2.light),
                        "serious": [False] * len(live_c.sra2.serious),
                        "incapacitated": False,
                        "light_wound_disadv": False,
                        "light_wound_taken_this_narration": False,
                    }
                )
                await save_state(_replace_combatant(live_state, live_c.model_copy(update={"sra2": cleared})))
                dlg.close()

            ui.button("Clear Wounds", on_click=_clear_wounds, color=None).props("flat dense").classes(
                "text-emerald-400 text-xs"
            )
            with ui.row().classes("gap-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Apply DV", icon="bolt", on_click=_apply_dv).props("unelevated color=negative")
    dlg.open()


def open_quick_conditions_dialog(
    get_state: Callable[[], CombatEncounterState],
    combatant_id: str,
    system_style: str,
    save_state: SaveStateFn,
) -> None:
    """Modal with system-aware condition toggle buttons + active condition rows below."""
    cur = _find_combatant(get_state(), combatant_id)
    if cur is None:
        return

    preset_conditions = conditions_for_style(system_style)
    is_ds = is_draw_steel_style(system_style)

    def _default_condition(name: str) -> ActiveCondition:
        if not is_ds:
            return ActiveCondition(name=name)
        if name.strip().lower() == "surprised":
            return ActiveCondition(name=name, note="EoR")
        return ActiveCondition(name=name, note="Save Ends")

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-2xl").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(f"Conditions — {cur.name}").classes("text-lg font-bold text-white")
            if cur.condition_immunities:
                ui.badge(f"Immune: {cur.condition_immunities}", color="blue-grey-4").props("outline").classes("text-xs")

        toggle_btns: dict[str, ui.button] = {}

        def _style_toggle_btn(btn: ui.button, is_on: bool) -> None:
            if is_on:
                btn.props("unelevated dense no-caps color=amber-9 icon=check", remove="outline")
                btn.classes(replace="text-xs px-2 text-amber-100 font-semibold")
            else:
                btn.props("outline dense no-caps", remove="unelevated color icon")
                btn.classes(replace="text-xs px-2 text-slate-300")

        def _sync_toggle_buttons() -> None:
            live_c = _find_combatant(get_state(), combatant_id)
            active_low = {c.name.strip().lower() for c in (live_c.conditions if live_c else [])}
            for low_name, btn in toggle_btns.items():
                _style_toggle_btn(btn, low_name in active_low)

        async def _toggle_preset(cond_name: str):
            live_state = get_state()
            c_now = _find_combatant(live_state, combatant_id)
            if c_now is None:
                return
            low = cond_name.strip().lower()
            if any(x.name.strip().lower() == low for x in c_now.conditions):
                new_conds = [x for x in c_now.conditions if x.name.strip().lower() != low]
            else:
                new_conds = list(c_now.conditions) + [_default_condition(cond_name)]
            await save_state(_replace_combatant(live_state, c_now.model_copy(update={"conditions": new_conds})))
            _sync_toggle_buttons()
            _active_list.refresh()

        # 1. System-aware toggle button grid (kept stable across clicks — no DOM teardown).
        ui.label("Toggle Conditions").classes("text-xs font-semibold uppercase tracking-wider text-gray-400 mt-1")
        initial_active = {c.name.strip().lower() for c in cur.conditions}
        with ui.row().classes("w-full flex-wrap gap-1.5 mt-1"):
            for cname in preset_conditions:
                is_on = cname.lower() in initial_active
                btn = ui.button(
                    cname,
                    on_click=lambda n=cname: _toggle_preset(n),
                    color=None,
                )
                _style_toggle_btn(btn, is_on)
                toggle_btns[cname.lower()] = btn

        # Custom condition quick-add.
        with ui.row().classes("w-full items-center gap-2 mt-2"):
            custom_in = ui.input(placeholder="Add custom condition (e.g. Hexed, Blessed, Hasted)…").props(
                "dense outlined"
            ).classes("flex-1")

            async def _add_custom():
                nm = (custom_in.value or "").strip()
                if not nm:
                    return
                live_state = get_state()
                c_now = _find_combatant(live_state, combatant_id)
                if c_now is None:
                    return
                new_conds = list(c_now.conditions) + [_default_condition(nm[:60])]
                await save_state(_replace_combatant(live_state, c_now.model_copy(update={"conditions": new_conds})))
                custom_in.set_value("")
                _sync_toggle_buttons()
                _active_list.refresh()

            custom_in.on("keydown.enter", _add_custom)
            ui.button("Add", icon="add", on_click=_add_custom).props("unelevated dense color=primary")

        ui.separator().classes("my-3")

        @ui.refreshable
        def _active_list():
            live_c = _find_combatant(get_state(), combatant_id)
            if live_c is None:
                return

            # 2. Active conditions list directly underneath with duration controls & trash delete.
            ui.label(f"Active Conditions ({len(live_c.conditions)})").classes(
                "text-xs font-semibold uppercase tracking-wider text-gray-400"
            )
            if not live_c.conditions:
                ui.label("No active conditions.").classes("text-xs text-gray-500 italic py-2")
            else:
                with ui.column().classes("w-full gap-1.5 mt-1 max-h-60 overflow-y-auto"):
                    for cond in live_c.conditions:
                        cond_id = cond.id

                        async def _update_cond(cid=cond_id, **fields):
                            live_state = get_state()
                            c_now = _find_combatant(live_state, combatant_id)
                            if c_now is None:
                                return
                            updated_conds = [
                                (x.model_copy(update=fields) if x.id == cid else x)
                                for x in c_now.conditions
                            ]
                            await save_state(
                                _replace_combatant(live_state, c_now.model_copy(update={"conditions": updated_conds}))
                            )
                            _active_list.refresh()

                        async def _step_rounds(delta: int, cid=cond_id):
                            live_state = get_state()
                            c_now = _find_combatant(live_state, combatant_id)
                            if c_now is None:
                                return
                            target_cond = next((x for x in c_now.conditions if x.id == cid), None)
                            if target_cond is None:
                                return
                            cur_r = target_cond.rounds_remaining
                            if cur_r is None:
                                next_r = 1 if delta > 0 else None
                            else:
                                next_r = cur_r + delta
                                if next_r <= 0:
                                    next_r = None
                            await _update_cond(cid, rounds_remaining=next_r)

                        async def _delete_cond(cid=cond_id):
                            live_state = get_state()
                            c_now = _find_combatant(live_state, combatant_id)
                            if c_now is None:
                                return
                            remaining = [x for x in c_now.conditions if x.id != cid]
                            await save_state(
                                _replace_combatant(live_state, c_now.model_copy(update={"conditions": remaining}))
                            )
                            _sync_toggle_buttons()
                            _active_list.refresh()

                        with ui.row().classes(
                            "w-full items-center gap-2 bg-slate-900/70 border border-gray-800 rounded px-2 py-1 flex-wrap"
                        ):
                            ui.badge(cond.name, color="amber-9").classes("text-xs font-semibold")

                            # Duration stepper (- / Nr or ∞ / +)
                            with ui.row().classes("items-center gap-0.5 no-wrap"):
                                ui.button(
                                    icon="remove",
                                    on_click=lambda cid=cond_id: _step_rounds(-1, cid),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-300").tooltip("Decrease rounds (0 = untimed)")
                                dur_lbl = f"{cond.rounds_remaining}r" if cond.rounds_remaining is not None else "∞"
                                ui.label(dur_lbl).classes("text-xs font-mono text-white w-8 text-center")
                                ui.button(
                                    icon="add",
                                    on_click=lambda cid=cond_id: _step_rounds(1, cid),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-300").tooltip("Add 1 round")

                            # Tick timing (End vs Start of turn) when timed
                            if cond.rounds_remaining is not None:
                                next_tick = "start" if cond.tick_on == "end" else "end"
                                tick_lbl = "End" if cond.tick_on == "end" else "Start"
                                ui.button(
                                    tick_lbl,
                                    on_click=lambda cid=cond_id, nt=next_tick: _update_cond(cid, tick_on=nt),
                                    color=None,
                                ).props("flat dense no-caps size=xs").classes("text-indigo-300 text-[11px]").tooltip(
                                    f"Ticks down at {tick_lbl.lower()} of this combatant's turn (click to switch)"
                                )

                            if is_ds:
                                ui.button(
                                    "EoT",
                                    on_click=lambda cid=cond_id: _update_cond(
                                        cid, rounds_remaining=1, tick_on="end", note="EoT"
                                    ),
                                    color=None,
                                ).props("outline dense no-caps size=xs").classes(
                                    "text-[10px] text-cyan-300 px-1.5"
                                ).tooltip("Expires at End of Turn (1r)")
                                ui.button(
                                    "Save Ends",
                                    on_click=lambda cid=cond_id: _update_cond(
                                        cid, rounds_remaining=None, tick_on="end", note="Save Ends"
                                    ),
                                    color=None,
                                ).props("outline dense no-caps size=xs").classes(
                                    "text-[10px] text-amber-300 px-1.5"
                                ).tooltip("Remains until a successful 6+ saving throw at End of Turn")

                            note_in = ui.input(
                                value=cond.note,
                                placeholder="Note (e.g. Save Ends, EoT)…" if is_ds else "Note (e.g. DC 14 CON)…",
                            ).props("dense borderless").classes("flex-1 min-w-[120px] text-xs")
                            note_in.on(
                                "blur",
                                lambda _, ni=note_in, cid=cond_id: _update_cond(cid, note=(ni.value or "").strip()[:120]),
                            )

                            ui.button(
                                icon="delete",
                                on_click=lambda cid=cond_id: _delete_cond(cid),
                                color=None,
                            ).props("flat round dense size=sm").classes("text-red-400").tooltip("Remove condition")

        _active_list()

        with ui.row().classes("w-full justify-end mt-3"):
            ui.button("Done", on_click=dlg.close).props("unelevated color=primary")
    dlg.open()


def open_draw_steel_stamina_dialog(
    get_state: Callable[[], CombatEncounterState],
    combatant_id: str,
    save_state: SaveStateFn,
) -> None:
    """Fast Stamina / Minion Squad Pool / Area-Cap / Temp Stamina modal for Draw Steel."""
    cur = _find_combatant(get_state(), combatant_id)
    if cur is None:
        return
    is_minion = cur.ds.organization == "minion"
    is_hero = cur.ds.organization == "hero"

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(f"Stamina — {cur.name}").classes("text-lg font-bold text-white")
            if is_minion:
                alive = minions_alive_count(cur)
                ui.badge(f"{alive}/{cur.ds.minion_count} alive • {cur.hp_current}/{cur.hp_max}", color="red-9").classes(
                    "font-mono text-xs"
                )
            else:
                st_txt = f"{cur.hp_current} / {cur.hp_max}" + (f" (+{cur.hp_temp} temp)" if cur.hp_temp > 0 else "")
                ui.badge(st_txt, color="indigo-9").classes("font-mono text-xs")

        if is_minion:
            each = max(1, int(cur.ds.minion_stamina_each or 1))
            thresholds = ", ".join(str(each * i) for i in range(1, cur.ds.minion_count + 1))
            ui.label(f"Shared Pool ({each} Stamina each • Drops at damage: {thresholds})").classes(
                "text-[11px] text-amber-300 mt-1"
            )
            if cur.ds.with_captain:
                ui.label(f"With Captain: {cur.ds.with_captain}").classes("text-[11px] text-cyan-300")
        else:
            winded = cur.hp_max // 2
            dying_txt = f" • Dying 0 to -{winded}" if is_hero else ""
            ui.label(f"Winded ≤ {winded}{dying_txt}").classes("text-[11px] text-slate-400 mt-1")

        if cur.immunities or cur.ds.weaknesses:
            with ui.row().classes("w-full flex-wrap gap-1 mt-1"):
                if cur.immunities:
                    ui.badge(f"Immune: {cur.immunities}", color="green-4").props("outline").classes("text-[11px]")
                if cur.ds.weaknesses:
                    ui.badge(f"Weak: {cur.ds.weaknesses}", color="red-4").props("outline").classes("text-[11px]")

        amt_in = ui.number(
            label="Damage / Healing Amount",
            value=None,
            min=0,
            step=1,
            placeholder="Enter amount…",
        ).props("dense outlined autofocus").classes("w-full mt-2")

        area_in = None
        if is_minion:
            area_in = ui.number(
                label="Area Effect: # minions hit (optional cap)",
                value=None,
                min=1,
                max=cur.ds.minion_count,
                step=1,
            ).props("dense outlined clearable").classes("w-full mt-1")

        async def _apply(mode: str):
            val = int(amt_in.value or 0)
            live_state = get_state()
            live_c = _find_combatant(live_state, combatant_id)
            if live_c is None:
                dlg.close()
                return
            area_k = int(area_in.value) if (area_in is not None and area_in.value not in (None, "")) else None
            updated_c, notice = apply_draw_steel_stamina(live_c, val, mode=mode, area_targets=area_k)  # type: ignore[arg-type]
            await save_state(_replace_combatant(live_state, updated_c))
            if notice:
                ui.notify(notice, type="warning" if "dropped" in notice or "Dying" in notice or "Dead" in notice else "info", position="top", timeout=5000)
            dlg.close()

        amt_in.on("keydown.enter", lambda: _apply("damage"))

        with ui.row().classes("w-full gap-2 mt-3"):
            ui.button("Damage", icon="local_fire_department", on_click=lambda: _apply("damage")).props(
                "unelevated color=negative"
            ).classes("flex-1")
            if not is_minion:
                ui.button("Heal", icon="favorite", on_click=lambda: _apply("heal")).props(
                    "unelevated color=positive"
                ).classes("flex-1")
                ui.button("Temp", icon="shield", on_click=lambda: _apply("temp")).props(
                    "unelevated color=cyan-8"
                ).classes("flex-1")
        with ui.row().classes("w-full justify-end mt-1"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
    dlg.open()


def open_daggerheart_damage_dialog(
    get_state: Callable[[], CombatEncounterState],
    combatant_id: str,
    save_state: SaveStateFn,
) -> None:
    """Threshold Damage (Minor 1 / Major 2 / Severe 3), Minion (X) Overflow, & Stress modal for Daggerheart."""
    cur = _find_combatant(get_state(), combatant_id)
    if cur is None:
        return
    dh = cur.dh
    is_minion = dh.adv_type == "minion"
    is_hero = dh.adv_type == "hero" or cur.disposition == "friendly"

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
            ui.label(f"Damage & Stress — {cur.name}").classes("text-lg font-bold text-white")
            if is_minion:
                ui.badge(f"{dh.minion_alive}/{dh.minion_count} alive", color="red-9").classes("font-mono text-xs")
            else:
                ui.badge(f"HP {dh.hp_marked}/{cur.hp_max} • Stress {dh.stress_marked}/{dh.stress_max}", color="deep-purple-8").classes(
                    "font-mono text-xs"
                )

        if is_minion:
            thresh = int(dh.minion_threshold or 3)
            ui.label(
                f"Minion ({thresh}): Any damage defeats 1 minion, plus 1 extra minion per {thresh} damage!"
            ).classes("text-xs text-amber-300 mt-1")
        elif dh.major_threshold is not None and dh.severe_threshold is not None:
            with ui.row().classes("w-full gap-1.5 flex-wrap mt-1"):
                ui.badge(f"Minor (<{dh.major_threshold}): 1 HP", color="blue-grey-8").classes("text-[11px] font-mono")
                ui.badge(f"Major ({dh.major_threshold}–{dh.severe_threshold - 1}): 2 HP", color="amber-9").classes("text-[11px] font-mono")
                ui.badge(f"Severe (≥{dh.severe_threshold}): 3 HP", color="red-9").classes("text-[11px] font-mono")
        else:
            ui.label("Thresholds: None (any damage marks 1 HP).").classes("text-xs text-slate-400 mt-1")

        dmg_in = ui.number(
            label="Incoming Raw Damage",
            value=None,
            min=0,
            step=1,
            placeholder="Enter raw damage roll…",
        ).props("dense outlined autofocus").classes("w-full mt-2")

        armor_cb = None
        if is_hero and dh.armor_score > dh.armor_slots_marked:
            rem_arm = dh.armor_score - dh.armor_slots_marked
            armor_cb = ui.checkbox(
                f"Mark 1 Armor Slot to reduce severity by 1 ({rem_arm} left)",
                value=False,
            ).props("dense").classes("text-xs text-sky-300 mt-1")

        async def _apply_raw():
            val = max(0, int(dmg_in.value or 0))
            if val <= 0:
                notify_error("Enter a positive damage amount.")
                return
            live_state = get_state()
            live_c = _find_combatant(live_state, combatant_id)
            if live_c is None:
                dlg.close()
                return
            upd_c, notice = apply_daggerheart_damage(
                live_c,
                val,
                armor_reduce=bool(armor_cb.value) if armor_cb is not None else False,
            )
            await save_state(_replace_combatant(live_state, upd_c))
            if notice:
                ui.notify(
                    notice,
                    type="warning" if ("DEFEATED" in notice or "WIPED" in notice or "half HP" in notice) else "info",
                    position="top",
                    timeout=5000,
                )
            dlg.close()

        dmg_in.on("keydown.enter", _apply_raw)

        ui.button("Apply Raw Damage", icon="bolt", on_click=_apply_raw).props("unelevated color=negative").classes("w-full mt-2")

        ui.separator().classes("my-2")
        ui.label("Direct HP Marks & Stress").classes("text-[11px] font-semibold uppercase tracking-wider text-slate-400")
        with ui.row().classes("w-full gap-1.5 flex-wrap mt-1"):
            async def _direct(marks: int):
                live_state = get_state()
                live_c = _find_combatant(live_state, combatant_id)
                if live_c is None:
                    dlg.close()
                    return
                upd_c, notice = apply_daggerheart_damage(live_c, direct_hp_marks=marks)
                await save_state(_replace_combatant(live_state, upd_c))
                if notice:
                    ui.notify(notice, type="info", position="top", timeout=3500)
                dlg.close()

            async def _stress(d: int):
                live_state = get_state()
                live_c = _find_combatant(live_state, combatant_id)
                if live_c is None:
                    dlg.close()
                    return
                upd_c, notice = adjust_daggerheart_stress(live_c, d)
                await save_state(_replace_combatant(live_state, upd_c))
                if notice:
                    ui.notify(notice, type="warning" if "VULNERABLE" in notice or "overflow" in notice else "info", position="top", timeout=4000)
                dlg.close()

            ui.button("+1 HP", on_click=lambda: _direct(1)).props("outline dense no-caps color=red-4").classes("text-xs")
            ui.button("+2 HP", on_click=lambda: _direct(2)).props("outline dense no-caps color=orange-4").classes("text-xs")
            ui.button("+3 HP", on_click=lambda: _direct(3)).props("outline dense no-caps color=red-6").classes("text-xs")
            ui.button("Clear 1 HP", on_click=lambda: _direct(-1)).props("outline dense no-caps color=green-4").classes("text-xs")
            if dh.stress_max > 0:
                ui.button("+1 Stress", on_click=lambda: _stress(1)).props("outline dense no-caps color=amber-4").classes("text-xs")
                ui.button("-1 Stress", on_click=lambda: _stress(-1)).props("outline dense no-caps color=teal-4").classes("text-xs")

        with ui.row().classes("w-full justify-end mt-2"):
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
    dlg.open()


def open_stat_block_dialog(
    combatant: Combatant,
    encounter_id: str,
    system_style: str,
    user,
) -> None:
    """In-page viewer for System Library stat blocks with pop-out link & Copy to Creature Catalog."""
    non_phb = (
        is_sra2_style(system_style)
        or is_draw_steel_style(system_style)
        or is_daggerheart_style(system_style)
        or ("wound threshold" in (combatant.stat_block_md or "").lower())
    )
    view_cfg = {"phb": not non_phb, "cols": 1}

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-3xl max-h-[85vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
            ui.label(combatant.name).classes("text-lg font-bold text-white")
            with ui.row().classes("items-center gap-2"):
                ui.switch(
                    "PHB",
                    value=view_cfg["phb"],
                    on_change=lambda e: (view_cfg.__setitem__("phb", bool(e.value)), _md_area.refresh()),
                ).props("dense")
                with ui.link(target=f"/combat/statblock/{encounter_id}/{combatant.id}", new_tab=True).classes("no-underline"):
                    ui.button("New Tab", icon="open_in_new", color=None).props("flat dense no-caps").classes(
                        "text-cyan-300 text-xs"
                    )

                @single_flight
                async def _copy_to_catalog():
                    parsed = parse_stat_block(combatant.stat_block_md or "")
                    async with service_session() as session:
                        created = await create_creature(
                            session,
                            user,
                            CreatureCreate(
                                name=combatant.name,
                                body_md=combatant.stat_block_md or "",
                                creature_type=parsed.get("creature_type", ""),
                                size=parsed.get("size", ""),
                                challenge_rating=parsed.get("challenge_rating", ""),
                                habitat="Any",
                                is_public=False,
                                columns=1,
                            ),
                        )
                    notify_success(f"Saved {created.name!r} to Creature Catalog")

                ui.button("Save to Catalog", icon="bookmark_add", on_click=_copy_to_catalog, color=None).props(
                    "flat dense no-caps"
                ).classes("text-emerald-300 text-xs")

        @ui.refreshable
        def _md_area():
            body = (combatant.stat_block_md or "").strip()
            if not body:
                ui.label("No stat block text stored for this combatant.").classes("text-sm text-gray-500 italic py-4")
                return
            if view_cfg["phb"]:
                render_markdown(body, classes="w-full px-2 py-1 phb")
            else:
                render_markdown(body, classes="w-full px-3 py-2 text-gray-200")

        _md_area()

        with ui.row().classes("w-full justify-end mt-2"):
            ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
    dlg.open()


def open_combatant_editor_dialog(
    get_state: Callable[[], CombatEncounterState],
    system_style: str,
    save_state: SaveStateFn,
    *,
    editing_id: str | None = None,
) -> None:
    """Full Add / Edit Combatant dialog (supports both 5e-family and SRA2 fields)."""
    cur_state = get_state()
    existing = _find_combatant(cur_state, editing_id) if editing_id else None
    is_edit = existing is not None
    sra2_mode = is_sra2_style(system_style)
    draw_steel_mode = is_draw_steel_style(system_style)
    daggerheart_mode = is_daggerheart_style(system_style)
    shadowdark_mode = is_shadowdark_style(system_style)
    show_calc = supports_difficulty_calculator(system_style)

    group_opts: dict[str, str] = {"": "Individual (No Group)"}
    for g in cur_state.init_groups:
        group_opts[g.id] = g.name

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-lg max-h-[88vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
        ui.label("Edit Combatant" if is_edit else "Add Custom / PC Combatant").classes(
            "text-lg font-bold text-white mb-2"
        )

        name_in = ui.input("Name", value=existing.name if is_edit else "").props("dense outlined").classes("w-full")

        with ui.row().classes("w-full gap-2 items-center"):
            disp_in = ui.select(
                options={"friendly": "Friendly (PC / Ally)", "neutral": "Neutral", "enemy": "Enemy"},
                value=existing.disposition if is_edit else "friendly",
                label="Disposition",
            ).props("dense outlined").classes("flex-1")
            grp_in = ui.select(
                options=group_opts,
                value=(existing.group_id or "") if (is_edit and existing.group_id in group_opts) else "",
                label="Narration Group" if sra2_mode else "Initiative Group",
            ).props("dense outlined").classes("flex-1")

        with ui.row().classes("w-full gap-4 items-center mt-1"):
            keep_in = ui.checkbox(
                "Keep (survives Clear & Copy Keeps)",
                value=existing.keep if is_edit else True,
            ).props("dense")
            vis_in = ui.checkbox(
                "Visible in Play Mode",
                value=existing.visible if is_edit else True,
            ).props("dense")
            conc_in = (
                None
                if (draw_steel_mode or daggerheart_mode)
                else ui.checkbox(
                    "Sustaining" if sra2_mode else "Concentrating",
                    value=existing.concentrating if is_edit else False,
                ).props("dense")
            )

        init_in = mod_in = None
        if not draw_steel_mode and not daggerheart_mode and not sra2_mode:
            with ui.row().classes("w-full gap-2 mt-1"):
                init_in = ui.number(
                    "Initiative (blank = unrolled)",
                    value=existing.initiative if is_edit else None,
                    step=1,
                ).props("dense outlined").classes("flex-1")
                mod_in = ui.number(
                    "Init Mod",
                    value=existing.init_mod if is_edit else 0,
                    step=1,
                ).props("dense outlined").classes("flex-1")

        # System-specific defense & health inputs.
        hp_max_in = hp_cur_in = hp_temp_in = ac_in = dr_in = None
        cr_in = level_in = role_in = heroic_lv_in = calc_inc_in = None
        armor_in = phys_in = ment_in = light_cnt_in = ser_cnt_in = None
        sra2_arch_in = sra2_tier_in = sra2_realm_in = sra2_edge_cur_in = sra2_edge_base_in = None
        sra2_fs_in = sra2_range_in = None
        ds_org_in = ds_role_in = ds_ev_in = ds_min_cnt_in = ds_min_ea_in = None
        ds_spd_in = ds_stb_in = ds_sz_in = ds_fs_in = ds_weak_in = ds_cap_in = ds_fam_in = ds_tpr_in = None
        dh_type_in = dh_tier_in = dh_diff_in = dh_maj_in = dh_sev_in = dh_hp_marked_in = None
        dh_stress_max_in = dh_stress_marked_in = dh_min_cnt_in = dh_min_thr_in = None
        dh_atk_in = dh_wpn_in = dh_rng_in = dh_dmg_in = dh_rel_in = dh_horde_in = None
        dh_slow_in = dh_evo_in = dh_pool_in = dh_env_type_in = dh_imp_in = dh_mot_in = None

        if daggerheart_mode:
            dh_cur = existing.dh if is_edit else DaggerheartCombatantState(
                adv_type="hero" if (disp_in.value == "friendly") else "standard"
            )
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_type_in = ui.select(
                    options={
                        "hero": "Hero (PC)",
                        "minion": "Minion (1 BP/grp)",
                        "social": "Social (1 BP)",
                        "support": "Support (1 BP)",
                        "horde": "Horde (2 BP)",
                        "ranged": "Ranged (2 BP)",
                        "skulk": "Skulk (2 BP)",
                        "standard": "Standard (2 BP)",
                        "leader": "Leader (3 BP)",
                        "bruiser": "Bruiser (4 BP)",
                        "solo": "Solo (5 BP)",
                        "environment": "Scene Environment (0 BP)",
                    },
                    value=dh_cur.adv_type,
                    label="Daggerheart Type",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[160px]")
                dh_tier_in = ui.number("Tier (1–4)", value=dh_cur.tier, min=1, max=4, step=1).props("dense outlined").classes("w-24")
                level_in = ui.number("PC Level (1–10)", value=(existing.level if is_edit else 1), min=1, max=10, step=1).props(
                    "dense outlined"
                ).classes("w-28")
                calc_inc_in = ui.select(
                    options={"auto": "Auto", "party": "+Party", "enemy": "+Enemy", "exclude": "Exclude"},
                    value=existing.calc_inclusion if is_edit else "auto",
                    label="Calc",
                ).props("dense outlined options-dense").classes("w-28")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_diff_in = ui.number("Difficulty / Evasion", value=dh_cur.difficulty, min=0, max=40, step=1).props("dense outlined").classes("w-32")
                dh_maj_in = ui.number("Major Thresh", value=dh_cur.major_threshold, min=0, max=200, step=1).props("dense outlined clearable").classes("w-28")
                dh_sev_in = ui.number("Severe Thresh", value=dh_cur.severe_threshold, min=0, max=300, step=1).props("dense outlined clearable").classes("w-28")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                hp_max_in = ui.number("Max HP", value=existing.hp_max if is_edit else 6, min=0, max=99, step=1).props("dense outlined").classes("flex-1 min-w-[85px]")
                dh_hp_marked_in = ui.number("HP Marked", value=dh_cur.hp_marked, min=0, max=99, step=1).props("dense outlined").classes("flex-1 min-w-[85px]")
                dh_stress_max_in = ui.number("Max Stress", value=dh_cur.stress_max, min=0, max=99, step=1).props("dense outlined").classes("flex-1 min-w-[85px]")
                dh_stress_marked_in = ui.number("Stress Marked", value=dh_cur.stress_marked, min=0, max=99, step=1).props("dense outlined").classes("flex-1 min-w-[85px]")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_min_cnt_in = ui.number("Minion Group Count", value=dh_cur.minion_count, min=1, max=24, step=1).props("dense outlined").classes("flex-1")
                dh_min_thr_in = ui.number("Minion (X) Overflow", value=dh_cur.minion_threshold or 3, min=0, max=50, step=1).props("dense outlined").classes("flex-1")
                dh_min_cnt_in.bind_visibility_from(dh_type_in, "value", backward=lambda v: v == "minion")
                dh_min_thr_in.bind_visibility_from(dh_type_in, "value", backward=lambda v: v == "minion")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                dh_atk_in = ui.input("ATK Mod", value=dh_cur.atk_mod).props("dense outlined").classes("w-20")
                dh_wpn_in = ui.input("Attack Name", value=dh_cur.weapon_name).props("dense outlined").classes("flex-1")
                dh_rng_in = ui.input("Range", value=dh_cur.weapon_range).props("dense outlined").classes("w-24")
                dh_dmg_in = ui.input("Damage", value=dh_cur.weapon_damage).props("dense outlined").classes("w-28")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap items-center"):
                dh_rel_in = ui.number("Relentless (X)", value=dh_cur.relentless_max, min=1, max=6, step=1).props("dense outlined").classes("w-28")
                dh_horde_in = ui.input("Horde Half-HP Dmg", value=dh_cur.horde_reduced_damage).props("dense outlined").classes("flex-1")
                dh_pool_in = ui.input("Shared Pool Name", value=dh_cur.pool_name).props("dense outlined").classes("flex-1")
            with ui.row().classes("w-full gap-4 mt-1 items-center"):
                dh_slow_in = ui.checkbox("Slow (needs prep spotlight)", value=dh_cur.is_slow).props("dense")
                dh_evo_in = ui.checkbox("Has Evolution phase", value=dh_cur.has_evolution).props("dense")
            dh_mot_in = ui.input("Motives & Tactics", value=dh_cur.motives).props("dense outlined").classes("w-full mt-1")
            with ui.row().classes("w-full gap-2 mt-1"):
                dh_env_type_in = ui.input("Env Type", value=dh_cur.env_type).props("dense outlined").classes("w-36")
                dh_imp_in = ui.input("Environment Impulses", value=dh_cur.impulses).props("dense outlined").classes("flex-1")
                dh_env_type_in.bind_visibility_from(dh_type_in, "value", backward=lambda v: v == "environment")
                dh_imp_in.bind_visibility_from(dh_type_in, "value", backward=lambda v: v == "environment")
        elif draw_steel_mode:
            ds_cur = existing.ds if is_edit else DrawSteelCombatantState(organization="hero" if (disp_in.value == "friendly") else "platoon")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                hp_max_in = ui.number("Max Stamina", value=existing.hp_max if is_edit else 21, min=0, step=1).props(
                    "dense outlined"
                ).classes("flex-1 min-w-[100px]")
                hp_cur_in = ui.number("Current Stamina", value=existing.hp_current if is_edit else 21, min=-999, step=1).props(
                    "dense outlined"
                ).classes("flex-1 min-w-[100px]")
                hp_temp_in = ui.number("Temp Stamina", value=existing.hp_temp if is_edit else 0, min=0, step=1).props(
                    "dense outlined"
                ).classes("w-28")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                level_in = ui.number("Level (1–10)", value=(existing.level if is_edit else 1), min=1, max=10, step=1).props(
                    "dense outlined"
                ).classes("w-24")
                ds_org_in = ui.select(
                    options={
                        "hero": "Hero (PC)",
                        "retainer": "Retainer / Ally",
                        "minion": "Minion Squad",
                        "horde": "Horde",
                        "platoon": "Platoon",
                        "elite": "Elite",
                        "leader": "Leader",
                        "solo": "Solo",
                        "terrain": "Dynamic Terrain",
                    },
                    value=ds_cur.organization,
                    label="Organization",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[130px]")
                ds_ev_in = ui.number("EV", value=ds_cur.ev, min=0, max=9999, step=1).props("dense outlined").classes("w-20")
                calc_inc_in = ui.select(
                    options={"auto": "Auto", "party": "+Party", "enemy": "+Enemy", "exclude": "Exclude"},
                    value=existing.calc_inclusion if is_edit else "auto",
                    label="Calc",
                ).props("dense outlined options-dense").classes("w-28")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                ds_min_cnt_in = ui.number("Squad Minions", value=ds_cur.minion_count, min=1, max=16, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                ds_min_ea_in = ui.number("Stamina / Minion", value=ds_cur.minion_stamina_each, min=1, max=999, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                ds_min_cnt_in.bind_visibility_from(ds_org_in, "value", backward=lambda v: v == "minion")
                ds_min_ea_in.bind_visibility_from(ds_org_in, "value", backward=lambda v: v == "minion")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                ds_role_in = ui.input("Role", value=ds_cur.role).props("dense outlined").classes("flex-1 min-w-[110px]")
                ds_sz_in = ui.input("Size", value=ds_cur.size).props("dense outlined").classes("w-16")
                ds_spd_in = ui.number("Speed", value=ds_cur.speed, min=0, max=50, step=1).props("dense outlined").classes("w-20")
                ds_stb_in = ui.number("Stab", value=ds_cur.stability, min=-20, max=50, step=1).props("dense outlined").classes("w-20")
                ds_fs_in = ui.number("Free Str", value=ds_cur.free_strike, min=0, max=99, step=1).props("dense outlined").classes("w-20")
                ds_tpr_in = ui.number("Turns/Rnd", value=ds_cur.turns_per_round, min=1, max=4, step=1).props(
                    "dense outlined"
                ).classes("w-24")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                ds_fam_in = ui.input("Monster Family (for Malice)", value=ds_cur.monster_family).props("dense outlined").classes("flex-1")
                ds_cap_in = ui.input("With Captain (Minions)", value=ds_cur.with_captain).props("dense outlined").classes("flex-1")
            ds_weak_in = ui.input("Damage Weaknesses", value=ds_cur.weaknesses).props("dense outlined").classes("w-full mt-1")
        elif sra2_mode:
            w = existing.sra2 if is_edit else Sra2CombatWounds(
                archetype="pc" if (disp_in.value == "friendly") else "regular_npc",
                edge_current=3 if (disp_in.value == "friendly") else 0,
                edge_base=3 if (disp_in.value == "friendly") else 0,
            )
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                sra2_arch_in = ui.select(
                    options={
                        "pc": "Runner (PC — has Edge)",
                        "prime_npc": "Prime NPC (has Edge)",
                        "regular_npc": "Regular NPC (no Edge)",
                    },
                    value=w.archetype,
                    label="Archetype",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[160px]")
                sra2_fs_in = ui.select(
                    options={
                        "none": "None (PC)",
                        "null": "Null (surrenders)",
                        "low": "Low (1st Light)",
                        "high": "High (1st Serious)",
                        "extreme": "Extreme (Incap)",
                    },
                    value=w.fighting_spirit,
                    label="Fighting Spirit",
                ).props("dense outlined options-dense").classes("w-36")
                sra2_range_in = ui.select(
                    options={"close": "Close", "short": "Short", "medium": "Medium", "long": "Long"},
                    value=w.range_band,
                    label="Range",
                ).props("dense outlined options-dense").classes("w-28")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap"):
                sra2_tier_in = ui.select(
                    options={
                        0: "Standard (1 Act, max 1E extra)",
                        1: "Tier 1 (+1E/scene, ∞ Edge Act)",
                        2: "Tier 2 (+1 Act/narr, +1E/scene)",
                        3: "Tier 3 (+1 Act/narr, +2E/scene)",
                    },
                    value=w.init_tier,
                    label="Initiative Amp Enhancement",
                ).props("dense outlined options-dense").classes("flex-1 min-w-[200px]")
                sra2_realm_in = ui.select(
                    options={
                        "all": "All Realms",
                        "physical": "Physical Only",
                        "astral": "Astral Only",
                        "vr": "VR / Jumped-In",
                    },
                    value=w.init_realm,
                    label="Amp Realm",
                ).props("dense outlined options-dense").classes("w-36")
            with ui.row().classes("w-full gap-2 mt-1 flex-wrap") as edge_row:
                sra2_edge_cur_in = ui.number("Current Edge", value=w.edge_current, min=0, max=99, step=1).props("dense outlined").classes("flex-1")
                sra2_edge_base_in = ui.number("Base Edge", value=w.edge_base, min=0, max=99, step=1).props("dense outlined").classes("flex-1")
                edge_row.bind_visibility_from(sra2_arch_in, "value", backward=lambda v: v in ("pc", "prime_npc"))
            with ui.row().classes("w-full gap-2 mt-1"):
                armor_in = ui.number("Armor", value=w.armor, min=0, step=1).props("dense outlined").classes("w-24")
                phys_in = ui.input(
                    "Physical Thresholds (DV > L/S/I)",
                    value=" / ".join(str(x) for x in w.phys_thresholds),
                ).props("dense outlined").classes("flex-1")
                ment_in = ui.input(
                    "Mental Thresholds (DV > L/S/I)",
                    value=" / ".join(str(x) for x in w.mental_thresholds),
                ).props("dense outlined").classes("flex-1")
            with ui.row().classes("w-full gap-2 mt-1"):
                light_cnt_in = ui.number("Light boxes", value=len(w.light), min=1, max=6, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                ser_cnt_in = ui.number("Serious boxes", value=len(w.serious), min=1, max=4, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
        else:
            with ui.row().classes("w-full gap-2 mt-1"):
                hp_max_in = ui.number("Max HP", value=existing.hp_max if is_edit else 20, min=0, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                hp_cur_in = ui.number("Current HP", value=existing.hp_current if is_edit else 20, min=0, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                hp_temp_in = ui.number("Temp HP", value=existing.hp_temp if is_edit else 0, min=0, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
            with ui.row().classes("w-full gap-2 mt-1"):
                ac_in = ui.number("AC", value=existing.ac if is_edit else 12, min=0, step=1).props(
                    "dense outlined"
                ).classes("flex-1")
                dr_in = ui.number("DR", value=existing.dr if is_edit else 0, min=0, step=1).props(
                    "dense outlined"
                ).classes("flex-1")

            if show_calc:
                ui.separator().classes("my-2")
                ui.label("Encounter Difficulty Stats").classes(
                    "text-xs font-semibold uppercase tracking-wider text-indigo-300"
                )
                with ui.row().classes("w-full gap-2 mt-1 items-center"):
                    level_label = "PC / Monster LV" if shadowdark_mode else "PC Level (optional)"
                    default_lv = existing.level if is_edit else (1 if (disp_in.value == "friendly" or shadowdark_mode) else None)
                    level_in = ui.number(
                        level_label,
                        value=default_lv,
                        min=0 if shadowdark_mode else 1,
                        max=20,
                        step=1,
                    ).props("dense outlined").classes("flex-1")
                    if not is_edit and not shadowdark_mode:
                        def _sync_new_level(e, lv_el=level_in):
                            if e.value == "enemy" and lv_el.value == 1:
                                lv_el.set_value(None)
                            elif e.value == "friendly" and lv_el.value in (None, ""):
                                lv_el.set_value(1)
                        disp_in.on_value_change(_sync_new_level)
                    if not shadowdark_mode:
                        cr_opts = {"": "Unset", **{c: f"CR {c}" for c in CR_OPTIONS}}
                        cur_cr = normalize_cr(existing.cr) if is_edit else None
                        cr_in = ui.select(
                            options=cr_opts,
                            value=cur_cr or "",
                            label="Challenge Rating (CR)",
                        ).props("dense outlined options-dense").classes("flex-1")
                    calc_inc_in = ui.select(
                        options={
                            "auto": "Auto (by Disposition)",
                            "party": "Include in Party / Ally",
                            "enemy": "Count as Enemy",
                            "exclude": "Exclude from Calc",
                        },
                        value=existing.calc_inclusion if is_edit else "auto",
                        label="Difficulty Calc",
                    ).props("dense outlined options-dense").classes("flex-1")

                if not shadowdark_mode:
                    with ui.row().classes("w-full gap-2 mt-1 items-center"):
                        role_in = ui.select(
                            options=dict(MONSTER_ROLE_OPTIONS),
                            value=existing.monster_role if is_edit else "standard",
                            label="Monster Role",
                        ).props("dense outlined options-dense").classes("flex-1")
                        heroic_lv_in = ui.number(
                            "Heroic Monster Level (1–20)",
                            value=existing.heroic_level if is_edit else 0,
                            min=0,
                            max=20,
                            step=1,
                        ).props("dense outlined").classes("flex-1")
                        heroic_lv_in.bind_visibility_from(role_in, "value", backward=lambda v: v == "heroic")

        vuln_in = None if (draw_steel_mode or daggerheart_mode) else ui.input("Vulnerabilities", value=existing.vulnerabilities if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        res_in = None if (draw_steel_mode or daggerheart_mode) else ui.input("Resistances", value=existing.resistances if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        imm_in = None if daggerheart_mode else ui.input("Damage Immunities", value=existing.immunities if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        cimm_in = None if (draw_steel_mode or daggerheart_mode) else ui.input("Condition Immunities", value=existing.condition_immunities if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        notes_in = ui.textarea("Notes", value=existing.notes if is_edit else "").props(
            "dense outlined rows=2"
        ).classes("w-full mt-1")

        def _parse_tri(raw: str, fallback: list[int]) -> list[int]:
            parts = [p.strip() for p in (raw or "").replace(",", "/").split("/") if p.strip()]
            try:
                nums = [int(p) for p in parts[:3]]
                return nums if len(nums) == 3 else fallback
            except ValueError:
                return fallback

        async def _save_click():
            nm = (name_in.value or "").strip()
            if not nm:
                notify_error("Name is required.")
                return
            live_state = get_state()
            init_val = int(init_in.value) if (init_in is not None and init_in.value not in (None, "")) else None
            gid_val = (grp_in.value or "").strip() or None

            if daggerheart_mode:
                prev_dh = existing.dh if is_edit else DaggerheartCombatantState()
                adv_t = str(dh_type_in.value or "standard")
                m_cnt = max(1, min(24, int(dh_min_cnt_in.value or 4))) if adv_t == "minion" else 1
                new_hp_max = m_cnt if adv_t == "minion" else (0 if adv_t == "environment" else max(0, int(hp_max_in.value or 6)))
                new_hp_marked = max(0, min(new_hp_max, int(dh_hp_marked_in.value or 0))) if new_hp_max > 0 else 0
                new_alive = max(0, m_cnt - new_hp_marked) if adv_t == "minion" else 1
                diff_v = max(0, min(40, int(dh_diff_in.value or 11)))
                maj_v = int(dh_maj_in.value) if dh_maj_in.value not in (None, "") else None
                sev_v = int(dh_sev_in.value) if dh_sev_in.value not in (None, "") else None
                dh_val = prev_dh.model_copy(
                    update={
                        "adv_type": adv_t,
                        "tier": max(1, min(4, int(dh_tier_in.value or 1))),
                        "difficulty": diff_v,
                        "major_threshold": maj_v,
                        "severe_threshold": sev_v,
                        "hp_marked": new_hp_marked,
                        "stress_max": max(0, min(99, int(dh_stress_max_in.value or 0))),
                        "stress_marked": max(0, min(99, int(dh_stress_marked_in.value or 0))),
                        "minion_count": m_cnt,
                        "minion_alive": new_alive if (not is_edit or prev_dh.minion_count != m_cnt) else min(m_cnt, prev_dh.minion_alive),
                        "minion_threshold": max(0, min(50, int(dh_min_thr_in.value or 3))) if adv_t == "minion" else 0,
                        "atk_mod": (dh_atk_in.value or "+0").strip()[:16],
                        "weapon_name": (dh_wpn_in.value or "").strip()[:80],
                        "weapon_range": (dh_rng_in.value or "").strip()[:40],
                        "weapon_damage": (dh_dmg_in.value or "").strip()[:60],
                        "relentless_max": max(1, min(6, int(dh_rel_in.value or 1))),
                        "horde_reduced_damage": (dh_horde_in.value or "").strip()[:60],
                        "pool_name": (dh_pool_in.value or "").strip()[:80],
                        "is_slow": bool(dh_slow_in.value),
                        "has_evolution": bool(dh_evo_in.value),
                        "motives": (dh_mot_in.value or "").strip()[:300],
                        "env_type": (dh_env_type_in.value or "").strip()[:40],
                        "impulses": (dh_imp_in.value or "").strip()[:300],
                    }
                )
                lv_val = max(1, min(10, int(level_in.value or 1))) if (adv_t == "hero" or disp_in.value == "friendly") else None
                extra = {
                    "hp_max": new_hp_max,
                    "hp_current": new_alive if adv_t == "minion" else max(0, new_hp_max - new_hp_marked),
                    "ac": diff_v,
                    "level": lv_val,
                    "calc_inclusion": calc_inc_in.value or "auto",
                    "dh": dh_val,
                }
            elif draw_steel_mode:
                prev_ds = existing.ds if is_edit else DrawSteelCombatantState()
                org = str(ds_org_in.value or "platoon")
                m_cnt = max(1, min(16, int(ds_min_cnt_in.value or 4)))
                m_ea = max(1, int(ds_min_ea_in.value or 5))
                new_max = max(0, int(hp_max_in.value or 0))
                if org == "minion" and (not is_edit or prev_ds.organization != "minion" or m_cnt != prev_ds.minion_count or m_ea != prev_ds.minion_stamina_each):
                    new_max = m_cnt * m_ea
                new_cur = int(hp_cur_in.value if hp_cur_in.value is not None else new_max)
                if org != "hero":
                    new_cur = max(0, new_cur)
                if org == "minion":
                    new_cur = min(new_max, new_cur)
                lv_val = max(1, min(10, int(level_in.value or 1)))
                tpr = max(1, min(4, int(ds_tpr_in.value or (2 if org == "solo" else 1))))
                ds_val = prev_ds.model_copy(
                    update={
                        "organization": org,
                        "role": (ds_role_in.value or "").strip()[:60],
                        "ev": max(0, int(ds_ev_in.value or 0)),
                        "minion_count": m_cnt,
                        "minion_stamina_each": m_ea,
                        "speed": max(0, int(ds_spd_in.value or 5)),
                        "stability": int(ds_stb_in.value or 0),
                        "size": (ds_sz_in.value or "1M").strip()[:16],
                        "free_strike": max(0, int(ds_fs_in.value or 0)),
                        "weaknesses": (ds_weak_in.value or "").strip()[:300],
                        "with_captain": (ds_cap_in.value or "").strip()[:200],
                        "monster_family": (ds_fam_in.value or "").strip()[:80],
                        "turns_per_round": tpr,
                    }
                )
                extra = {
                    "hp_max": new_max,
                    "hp_current": new_cur,
                    "hp_temp": max(0, int(hp_temp_in.value or 0)),
                    "level": lv_val,
                    "calc_inclusion": calc_inc_in.value or "auto",
                    "ds": ds_val,
                }
            elif sra2_mode:
                prev_w = existing.sra2 if is_edit else Sra2CombatWounds()
                l_cnt = max(1, min(6, int(light_cnt_in.value or 2)))
                s_cnt = max(1, min(4, int(ser_cnt_in.value or 1)))
                new_light = (prev_w.light + [False] * l_cnt)[:l_cnt]
                new_ser = (prev_w.serious + [False] * s_cnt)[:s_cnt]
                arch_v = str(sra2_arch_in.value or "regular_npc")
                sra2_val = prev_w.model_copy(
                    update={
                        "armor": max(0, int(armor_in.value or 0)),
                        "phys_thresholds": _parse_tri(phys_in.value or "", prev_w.phys_thresholds),
                        "mental_thresholds": _parse_tri(ment_in.value or "", prev_w.mental_thresholds),
                        "light": new_light,
                        "serious": new_ser,
                        "archetype": arch_v,
                        "init_tier": max(0, min(3, int(sra2_tier_in.value or 0))),
                        "init_realm": str(sra2_realm_in.value or "all"),
                        "edge_current": max(0, min(99, int(sra2_edge_cur_in.value or 0))) if arch_v in ("pc", "prime_npc") else 0,
                        "edge_base": max(0, min(99, int(sra2_edge_base_in.value or 0))) if arch_v in ("pc", "prime_npc") else 0,
                        "fighting_spirit": str(sra2_fs_in.value or "none"),
                        "range_band": str(sra2_range_in.value or "short"),
                    }
                )
                extra = {"sra2": sra2_val}
            else:
                new_max = max(0, int(hp_max_in.value or 0))
                new_cur = max(0, int(hp_cur_in.value if hp_cur_in.value is not None else new_max))
                lv_val = (
                    max(0 if shadowdark_mode else 1, min(20, int(level_in.value)))
                    if (level_in is not None and level_in.value not in (None, ""))
                    else None
                )
                cr_val = normalize_cr(cr_in.value) if cr_in is not None else (existing.cr if is_edit else None)
                inc_val = (calc_inc_in.value or "auto") if calc_inc_in is not None else (existing.calc_inclusion if is_edit else "auto")
                role_val = (role_in.value or "standard") if role_in is not None else (existing.monster_role if is_edit else "standard")
                heroic_val = (
                    max(0, min(20, int(heroic_lv_in.value or 0)))
                    if (heroic_lv_in is not None and role_val == "heroic")
                    else 0
                )
                extra = {
                    "hp_max": new_max,
                    "hp_current": new_cur,
                    "hp_temp": max(0, int(hp_temp_in.value or 0)),
                    "ac": max(0, int(ac_in.value or 0)),
                    "dr": max(0, int(dr_in.value or 0)),
                    "level": lv_val,
                    "cr": cr_val,
                    "calc_inclusion": inc_val,
                    "monster_role": role_val,
                    "heroic_level": heroic_val,
                }

            common = {
                "name": nm[:100],
                "disposition": disp_in.value or "enemy",
                "keep": bool(keep_in.value),
                "visible": bool(vis_in.value),
                "concentrating": bool(conc_in.value) if conc_in is not None else False,
                "group_id": gid_val,
                "initiative": init_val,
                "init_mod": int(mod_in.value or 0) if mod_in is not None else 0,
                "vulnerabilities": (vuln_in.value or "").strip()[:500] if vuln_in is not None else "",
                "resistances": (res_in.value or "").strip()[:500] if res_in is not None else "",
                "immunities": (imm_in.value or "").strip()[:500] if imm_in is not None else "",
                "condition_immunities": (cimm_in.value or "").strip()[:500] if cimm_in is not None else "",
                "notes": (notes_in.value or "").strip()[:2000],
                **extra,
            }

            if is_edit and existing is not None:
                live_existing = _find_combatant(live_state, existing.id)
                if live_existing is None:
                    dlg.close()
                    return
                updated = live_existing.model_copy(update=common)
                await save_state(_replace_combatant(live_state, updated))
            else:
                out = live_state.model_copy(deep=True)
                out.combatants.append(Combatant(id=str(uuid.uuid4()), **common))
                await save_state(out)
            dlg.close()

        with ui.row().classes("w-full justify-end gap-2 mt-3"):
            ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
            ui.button("Save" if is_edit else "Add", on_click=_save_click).props("unelevated color=primary")
    dlg.open()
