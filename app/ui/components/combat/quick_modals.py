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
    Sra2CombatWounds,
)
from app.schemas.creature import CreatureCreate
from app.services.combat_conditions import conditions_for_style, is_sra2_style
from app.services.combat_difficulty import (
    CR_OPTIONS,
    is_a5e_style,
    is_shadowdark_style,
    normalize_cr,
    resolve_calculator_id,
    supports_difficulty_calculator,
)
from app.services.combat_engine import apply_hp_delta, apply_sra2_damage
from app.services.creature_parser import parse_stat_block
from app.services.creature_service import create_creature
from app.services.session import service_session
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
) -> None:
    """Quick incoming-DV damage calculator for Shadowrun: Anarchy 2.0 combatants."""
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
                f"Phys {' / '.join(str(x) for x in w.phys_thresholds)}",
                color="red-9",
            ).props("outline").classes("text-xs font-mono")
            ui.badge(
                f"Mental {' / '.join(str(x) for x in w.mental_thresholds)}",
                color="purple-9",
            ).props("outline").classes("text-xs font-mono")
        if cur.immunities:
            ui.badge(f"Imm: {cur.immunities}", color="purple-9").classes("text-[11px] mt-1")

        track_toggle = ui.toggle(
            options={"physical": "Physical", "mental": "Mental / Stun"},
            value="physical",
        ).props("dense unelevated size=sm").classes("w-full mt-2")

        dv_in = ui.number(
            label="Incoming DV",
            value=None,
            min=0,
            step=1,
            placeholder="Enter attack DV…",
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

    dlg = _create_modal_dialog()
    with dlg, ui.card().classes("w-full max-w-2xl").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(f"Conditions — {cur.name}").classes("text-lg font-bold text-white")
            if cur.condition_immunities:
                ui.badge(f"Immune: {cur.condition_immunities}", color="slate-8").props("outline").classes("text-xs")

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
                new_conds = list(c_now.conditions) + [ActiveCondition(name=cond_name)]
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
                new_conds = list(c_now.conditions) + [ActiveCondition(name=nm[:60])]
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

                            note_in = ui.input(
                                value=cond.note,
                                placeholder="Note (e.g. DC 14 CON)…",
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


def open_stat_block_dialog(
    combatant: Combatant,
    encounter_id: str,
    system_style: str,
    user,
) -> None:
    """In-page viewer for System Library stat blocks with pop-out link & Copy to Creature Catalog."""
    sra2 = is_sra2_style(system_style) or ("wound threshold" in (combatant.stat_block_md or "").lower())
    view_cfg = {"phb": not sra2, "cols": 1}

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

                async def _copy_to_catalog():
                    parsed = parse_stat_block(combatant.stat_block_md or "")
                    async with service_session() as session:
                        created = await create_creature(
                            session,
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
                            user,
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
    shadowdark_mode = is_shadowdark_style(system_style)
    show_calc = supports_difficulty_calculator(system_style)
    active_calc = resolve_calculator_id(system_style, cur_state.difficulty.calculator)
    show_a5e_roles = (
        is_a5e_style(system_style)
        or active_calc == "a5e"
        or (is_edit and existing is not None and existing.monster_role != "standard")
    )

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
                label="Initiative Group",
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
            conc_in = ui.checkbox(
                "Sustaining" if sra2_mode else "Concentrating",
                value=existing.concentrating if is_edit else False,
            ).props("dense")

        with ui.row().classes("w-full gap-2 mt-1"):
            init_in = ui.number(
                "Initiative (blank = unrolled)",
                value=existing.initiative if is_edit else None,
                step=1,
            ).props("dense outlined").classes("flex-1")
            mod_in = ui.number(
                "AGI / Init Mod" if sra2_mode else "Init Mod",
                value=existing.init_mod if is_edit else 0,
                step=1,
            ).props("dense outlined").classes("flex-1")

        # System-specific defense & health inputs.
        hp_max_in = hp_cur_in = hp_temp_in = ac_in = dr_in = None
        cr_in = level_in = role_in = heroic_lv_in = calc_inc_in = None
        armor_in = phys_in = ment_in = light_cnt_in = ser_cnt_in = None

        if sra2_mode:
            w = existing.sra2 if is_edit else Sra2CombatWounds()
            with ui.row().classes("w-full gap-2 mt-1"):
                armor_in = ui.number("Armor", value=w.armor, min=0, step=1).props("dense outlined").classes("w-24")
                phys_in = ui.input(
                    "Physical Thresholds (L/S/I)",
                    value=" / ".join(str(x) for x in w.phys_thresholds),
                ).props("dense outlined").classes("flex-1")
                ment_in = ui.input(
                    "Mental Thresholds (L/S/I)",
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

                if show_a5e_roles and not shadowdark_mode:
                    with ui.row().classes("w-full gap-2 mt-1 items-center"):
                        role_in = ui.select(
                            options={
                                "standard": "Standard",
                                "elite": "Elite (×2 CR)",
                                "horde": "Horde (40%/20%)",
                                "heroic": "Heroic (+Lv)",
                            },
                            value=existing.monster_role if is_edit else "standard",
                            label="A5e Monster Type",
                        ).props("dense outlined options-dense").classes("flex-1")
                        heroic_lv_in = ui.number(
                            "Heroic Monster Level (1–20)",
                            value=existing.heroic_level if is_edit else 0,
                            min=0,
                            max=20,
                            step=1,
                        ).props("dense outlined").classes("flex-1")
                        heroic_lv_in.bind_visibility_from(role_in, "value", backward=lambda v: v == "heroic")

        vuln_in = ui.input("Vulnerabilities", value=existing.vulnerabilities if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        res_in = ui.input("Resistances", value=existing.resistances if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        imm_in = ui.input("Damage Immunities", value=existing.immunities if is_edit else "").props(
            "dense outlined"
        ).classes("w-full mt-1")
        cimm_in = ui.input("Condition Immunities", value=existing.condition_immunities if is_edit else "").props(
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
            init_val = int(init_in.value) if init_in.value not in (None, "") else None
            gid_val = (grp_in.value or "").strip() or None

            if sra2_mode:
                prev_w = existing.sra2 if is_edit else Sra2CombatWounds()
                l_cnt = max(1, min(6, int(light_cnt_in.value or 2)))
                s_cnt = max(1, min(4, int(ser_cnt_in.value or 1)))
                new_light = (prev_w.light + [False] * l_cnt)[:l_cnt]
                new_ser = (prev_w.serious + [False] * s_cnt)[:s_cnt]
                sra2_val = prev_w.model_copy(
                    update={
                        "armor": max(0, int(armor_in.value or 0)),
                        "phys_thresholds": _parse_tri(phys_in.value or "", prev_w.phys_thresholds),
                        "mental_thresholds": _parse_tri(ment_in.value or "", prev_w.mental_thresholds),
                        "light": new_light,
                        "serious": new_ser,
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
                "concentrating": bool(conc_in.value),
                "group_id": gid_val,
                "initiative": init_val,
                "init_mod": int(mod_in.value or 0),
                "vulnerabilities": (vuln_in.value or "").strip()[:500],
                "resistances": (res_in.value or "").strip()[:500],
                "immunities": (imm_in.value or "").strip()[:500],
                "condition_immunities": (cimm_in.value or "").strip()[:500],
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
