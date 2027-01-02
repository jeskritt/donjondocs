"""
AI Helper Docstring
Purpose: Draw Steel Character tab core cards — Characteristics & Potency (`Might`, `Agility`, `Reason`, `Intuition`, `Presence`), Stamina / Recoveries / Catch Breath / Heroic Resource / Surges / Progression, and Tactical Stats (Size, Speed, Disengage, Stability, Immunities/Weaknesses) + 9-Condition tracker (`EoT` / `Save Ends`).
Interactions:
- `app.schemas.draw_steel`: `DRAW_STEEL_CHARACTERISTICS`, `DRAW_STEEL_CONDITIONS`.
- Uses `character_sheet.py`'s `_save()` and `_apply_rest("catch_breath", {})`.
"""

from __future__ import annotations

from nicegui import ui

from app.schemas.draw_steel import DRAW_STEEL_CHARACTERISTICS, DRAW_STEEL_CONDITIONS
from app.ui.components.sheet.helpers import render_pm_adjuster
from app.ui.theme import DIALOG_CARD_STYLE


_DURATION_LABELS: dict[str, str] = {
    "eot": "EoT",
    "save_ends": "Save Ends",
    "other": "Ongoing",
}
_DURATION_CYCLE = ("save_ends", "eot", "other")


def _render_draw_steel_characteristics_and_vitals(state, char_id, user, _save, _apply_rest):
    """Render Characteristics + Potency, Stamina/Recoveries/Resources, and Tactical/Conditions."""

    def _open_characteristics_dialog() -> None:
        cs = state["cs"]
        inputs: dict[str, ui.number] = {}
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("Edit Characteristics & Potency").classes("text-lg font-bold text-white")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                for key, label, code in DRAW_STEEL_CHARACTERISTICS:
                    inputs[key] = ui.number(
                        f"{label} ({code})",
                        value=int(getattr(cs, key, 0)),
                        min=-5,
                        max=10,
                        step=1,
                    ).props("dense outlined dark").classes("w-28")

            pot_opts = {"": "Auto (Class / Highest)", **{k: lbl for k, lbl, _ in DRAW_STEEL_CHARACTERISTICS}}
            pot_sel = ui.select(
                options=pot_opts,
                value=cs.potency_characteristic if cs.potency_characteristic in pot_opts else "",
                label="Potency Characteristic",
            ).props("dense outlined dark").classes("w-full")

            async def _commit() -> None:
                upd = {k: int(inp.value or 0) for k, inp in inputs.items()}
                upd["potency_characteristic"] = str(pot_sel.value or "")
                await _save(upd)
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    def _open_vitals_edit_dialog() -> None:
        cs = state["cs"]
        vitals = state["vd"]["vitals"]
        open_mod_fn = state.get("open_draw_steel_modifier_editor")
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("Edit Stamina, Recoveries & Progression").classes("text-lg font-bold text-white")

            # Active Stamina / Recoveries modifier summary + quick shortcut
            stam_parts = [f"Base {vitals['stamina_base_max']}"]
            if vitals.get("stamina_kit_bonus"):
                stam_parts.append(f"Kit {vitals['stamina_kit_bonus']:+d}")
            if vitals.get("stamina_other_bonus"):
                stam_parts.append(f"Item/Mod {vitals['stamina_other_bonus']:+d}")
            with ui.column().classes(
                "w-full gap-1.5 px-3 py-2 rounded-lg bg-slate-900/80 border border-slate-800 text-xs"
            ):
                ui.label(f"Effective Max Stamina: {vitals['stamina_max']} ({' '.join(stam_parts)})").classes(
                    "text-slate-200 font-semibold"
                )
                if vitals.get("recoveries_bonus") or vitals.get("recovery_value_bonus"):
                    ui.label(
                        f"Effective Recoveries: {vitals['recoveries_max']} • Recovery Value: +{vitals['recovery_value']}"
                    ).classes("text-sky-300")
                if callable(open_mod_fn):
                    def _jump_to_add_mod() -> None:
                        dlg.close()
                        open_mod_fn(None)
                    with ui.row().classes("w-full items-center justify-between gap-2 pt-0.5"):
                        ui.label("Need to add magic item / treasure Stamina or Recoveries?").classes(
                            "text-[11px] text-slate-400"
                        )
                        ui.button(
                            "Add Item Bonus",
                            icon="add",
                            on_click=_jump_to_add_mod,
                            color=None,
                        ).props("outline dense no-caps size=xs").classes(
                            "text-amber-300 border-amber-700/70 px-2"
                        )

            with ui.row().classes("w-full gap-2"):
                s_max = ui.number("Base Max Stamina", value=cs.stamina_max, min=1, max=999, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                s_cur = ui.number("Current Stamina", value=cs.stamina_current, min=-500, max=999, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                s_tmp = ui.number("Temp Stamina", value=cs.stamina_temp, min=0, max=500, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")

            with ui.row().classes("w-full gap-2"):
                r_cur = ui.number("Recoveries Left", value=cs.recoveries_current, min=0, max=50, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                r_max = ui.number("Max Recoveries", value=cs.recoveries_max, min=0, max=50, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                r_val = ui.number(
                    "Recovery Value Override",
                    value=cs.recovery_value_override,
                    min=1,
                    max=500,
                    step=1,
                ).props("dense outlined dark clearable").classes("flex-1")

            with ui.row().classes("w-full gap-2"):
                xp_in = ui.number("XP", value=cs.xp, min=0, max=9999, step=1).props("dense outlined dark").classes("flex-1")
                ht_in = ui.number("Hero Tokens", value=cs.hero_tokens, min=0, max=99, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")

            async def _commit() -> None:
                await _save(
                    {
                        "stamina_max": max(1, int(s_max.value or 1)),
                        "stamina_current": int(s_cur.value or 0),
                        "stamina_temp": max(0, int(s_tmp.value or 0)),
                        "recoveries_current": max(0, int(r_cur.value or 0)),
                        "recoveries_max": max(0, int(r_max.value or 0)),
                        "recovery_value_override": int(r_val.value) if r_val.value not in (None, "") else None,
                        "xp": max(0, int(xp_in.value or 0)),
                        "hero_tokens": max(0, int(ht_in.value or 0)),
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    def _open_tactical_edit_dialog() -> None:
        cs = state["cs"]
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-md p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("Edit Tactical Stats & Defenses").classes("text-lg font-bold text-white")
            with ui.row().classes("w-full gap-2"):
                size_in = ui.input("Size", value=cs.size, placeholder="1T, 1S, 1M, 1L, 2").props(
                    "dense outlined dark"
                ).classes("w-24")
                spd_in = ui.number("Base Speed", value=cs.base_speed, min=0, max=30, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                dis_in = ui.number("Base Disengage", value=cs.base_disengage, min=0, max=20, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")
                stb_in = ui.number("Base Stability", value=cs.base_stability, min=-10, max=20, step=1).props(
                    "dense outlined dark"
                ).classes("flex-1")

            imm_in = ui.input(
                "Damage Immunities (comma-separated)",
                value=", ".join(cs.immunities or []),
                placeholder="e.g. Fire 5, Corruption 3",
            ).props("dense outlined dark").classes("w-full")
            weak_in = ui.input(
                "Damage Weaknesses (comma-separated)",
                value=", ".join(cs.weaknesses or []),
                placeholder="e.g. Cold 3",
            ).props("dense outlined dark").classes("w-full")

            async def _commit() -> None:
                await _save(
                    {
                        "size": (size_in.value or "1M").strip(),
                        "base_speed": max(0, int(spd_in.value or 0)),
                        "base_disengage": max(0, int(dis_in.value or 0)),
                        "base_stability": int(stb_in.value or 0),
                        "immunities": [x.strip() for x in (imm_in.value or "").split(",") if x.strip()],
                        "weaknesses": [x.strip() for x in (weak_in.value or "").split(",") if x.strip()],
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    async def _apply_damage(amount: int) -> None:
        if amount <= 0:
            return
        cs = state["cs"]
        temp = int(cs.stamina_temp)
        cur = int(cs.stamina_current)
        absorbed = min(temp, amount)
        rem = amount - absorbed
        await _save({"stamina_temp": temp - absorbed, "stamina_current": cur - rem})

    async def _apply_heal(amount: int) -> None:
        if amount <= 0:
            return
        cs = state["cs"]
        eff_max = int(state["vd"]["vitals"]["stamina_max"])
        await _save({"stamina_current": min(eff_max, int(cs.stamina_current) + amount)})

    async def _toggle_condition(cond_name: str) -> None:
        cs = state["cs"]
        conds = [c.model_dump() for c in cs.conditions]
        idx = next((i for i, c in enumerate(conds) if c["name"] == cond_name), None)
        if idx is None:
            conds.append({"name": cond_name, "duration": "save_ends", "note": ""})
        else:
            cur_dur = conds[idx]["duration"]
            if cur_dur == "other":
                conds.pop(idx)
            else:
                next_dur = _DURATION_CYCLE[(_DURATION_CYCLE.index(cur_dur) + 1) % len(_DURATION_CYCLE)]
                conds[idx]["duration"] = next_dur
        await _save({"conditions": conds})

    async def _remove_condition(cond_name: str) -> None:
        cs = state["cs"]
        conds = [c.model_dump() for c in cs.conditions if c.name != cond_name]
        await _save({"conditions": conds})

    @ui.refreshable
    def _section():
        vd = state["vd"]
        cs = state["cs"]
        vitals = vd["vitals"]
        pot = vd["potency"]
        tact = vd["tactical"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-3 gap-4 items-start"):
            # --- Card 1: Characteristics & Potency ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Characteristics").classes("text-base font-bold text-white")
                    ui.button(icon="edit", on_click=_open_characteristics_dialog, color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400")

                with ui.element("div").classes("w-full grid grid-cols-5 gap-2"):
                    for ch in vd["characteristics"]:
                        with ui.column().classes(
                            "items-center p-2 rounded-lg bg-[#141420] border border-slate-700/70 cursor-pointer hover:border-rose-500/60"
                        ).on("click", _open_characteristics_dialog):
                            ui.label(ch["code"]).classes("text-[10px] font-bold text-rose-300")
                            ui.label(ch["display"]).classes("text-2xl font-bold text-white leading-tight")
                            ui.label(ch["label"]).classes("text-[10px] text-slate-400 truncate max-w-full")

                # Potency bar
                with ui.row().classes(
                    "w-full items-center justify-between px-3 py-2 rounded-lg bg-slate-900/80 border border-slate-800"
                ):
                    ui.label(f"Potency ({pot['base_attr']})").classes("text-xs font-semibold text-slate-300")
                    with ui.row().classes("gap-3 text-xs"):
                        ui.label(f"Weak {pot['weak']}").classes("text-slate-400 font-semibold")
                        ui.label(f"Avg {pot['average']}").classes("text-amber-300 font-semibold")
                        ui.label(f"Strong {pot['strong']}").classes("text-rose-300 font-bold")

                # Progression quick strip
                xp_next = vd.get("top_bar", {}).get("xp_next_level")
                xp_label = f"XP: {cs.xp} / {xp_next} (Lvl {cs.level + 1})" if xp_next is not None else f"XP: {cs.xp}"
                with ui.row().classes("w-full justify-between items-center pt-1 text-xs text-slate-400"):
                    with ui.row().classes("items-center gap-1"):
                        ui.label(xp_label).classes("font-semibold text-indigo-300 cursor-pointer").on(
                            "click", _open_vitals_edit_dialog
                        ).tooltip("Click to edit XP & progression")
                        render_pm_adjuster(
                            lambda d: _save({"xp": max(0, int(state["cs"].xp) + d)}),
                            minus_tooltip="-1 XP",
                            plus_tooltip="+1 XP",
                        )
                    with ui.row().classes("items-center gap-1"):
                        ui.label(f"Hero Tokens: {cs.hero_tokens}").classes("font-semibold text-cyan-300")
                        render_pm_adjuster(
                            lambda d: _save({"hero_tokens": max(0, int(state["cs"].hero_tokens) + d)}),
                            minus_tooltip="-1 Hero Token",
                            plus_tooltip="+1 Hero Token",
                        )

            # --- Card 2: Stamina, Recoveries & Catch Breath ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Stamina & Recoveries").classes("text-base font-bold text-white")
                    ui.button(icon="edit", on_click=_open_vitals_edit_dialog, color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400")

                st_state = vitals["stamina_state"]
                bar_color = {
                    "healthy": "positive",
                    "winded": "warning",
                    "dying": "negative",
                    "dead": "negative",
                }.get(st_state, "positive")
                ratio = max(0.0, min(1.0, vitals["stamina_current"] / max(1, vitals["stamina_max"])))

                with ui.row().classes("w-full items-baseline justify-between"):
                    stam_parts = [f"Base {vitals['stamina_base_max']}"]
                    if vitals.get("stamina_kit_bonus"):
                        stam_parts.append(f"Kit {vitals['stamina_kit_bonus']:+d}")
                    if vitals.get("stamina_other_bonus"):
                        stam_parts.append(f"Mod {vitals['stamina_other_bonus']:+d}")
                    kit_tip = " ".join(stam_parts)
                    ui.label(f"{vitals['stamina_current']} / {vitals['stamina_max']}").classes(
                        "text-3xl font-bold text-white cursor-help"
                    ).tooltip(kit_tip)
                    with ui.row().classes("gap-2 text-[11px]"):
                        if vitals["stamina_temp"]:
                            ui.badge(f"Temp +{vitals['stamina_temp']}", color="cyan-8")
                        ui.badge(f"Winded ≤ {vitals['winded']}", color="amber-9")
                        ui.badge(f"Dying 0 to {vitals['dying_limit']}", color="red-9")

                ui.linear_progress(value=ratio, show_value=False, color=bar_color).classes("w-full rounded")

                # Quick Damage / Heal row
                with ui.row().classes("w-full items-center gap-2 flex-nowrap"):
                    amt_in = ui.number(value=5, min=1, max=500, step=1).props("dense outlined dark").classes("w-20")
                    ui.button(
                        "Damage",
                        icon="heart_broken",
                        on_click=lambda: _apply_damage(int(amt_in.value or 0)),
                        color=None,
                    ).props("unelevated dense no-caps").classes("bg-red-700 hover:bg-red-600 text-white px-2.5 flex-1")
                    ui.button(
                        "Heal",
                        icon="favorite",
                        on_click=lambda: _apply_heal(int(amt_in.value or 0)),
                        color=None,
                    ).props("unelevated dense no-caps").classes("bg-emerald-700 hover:bg-emerald-600 text-white px-2.5 flex-1")

                # Recoveries + 1-click Catch Breath
                recov_tip = (
                    f"Base {vitals['recoveries_base_max']} {vitals['recoveries_bonus']:+d} Mod"
                    if vitals.get("recoveries_bonus")
                    else f"Base Max {vitals['recoveries_base_max']}"
                )
                rval_tip = (
                    f"Manual override ({vitals['recovery_value_override']})"
                    if vitals.get("recovery_value_override") is not None
                    else (
                        f"Floor(Stamina / 3) {vitals['recovery_value_bonus']:+d} Mod"
                        if vitals.get("recovery_value_bonus")
                        else "Floor(Max Stamina / 3)"
                    )
                )
                with ui.row().classes(
                    "w-full items-center justify-between gap-2 px-3 py-2 rounded-lg bg-slate-900/80 border border-slate-800"
                ):
                    with ui.column().classes("gap-0"):
                        ui.label(
                            f"Recoveries: {vitals['recoveries_current']} / {vitals['recoveries_max']}"
                        ).classes("text-xs font-bold text-sky-300 cursor-help").tooltip(recov_tip)
                        ui.label(f"Recovery Value: +{vitals['recovery_value']} Stamina").classes(
                            "text-[11px] text-slate-400 cursor-help"
                        ).tooltip(rval_tip)
                    ui.button(
                        "Catch Breath",
                        icon="healing",
                        on_click=lambda: _apply_rest("catch_breath", {}),
                        color=None,
                    ).props(
                        "unelevated dense no-caps" + (" disable" if vitals["recoveries_current"] <= 0 else "")
                    ).classes("bg-sky-700 hover:bg-sky-600 text-white px-2.5 text-xs")

            # --- Card 3: Tactical Stats & Conditions ---
            with ui.card().classes("w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Tactical & Conditions").classes("text-base font-bold text-white")
                    ui.button(icon="edit", on_click=_open_tactical_edit_dialog, color=None).props(
                        "flat round dense size=sm"
                    ).classes("text-slate-400")

                with ui.element("div").classes("w-full grid grid-cols-4 gap-2"):
                    for lbl, val, tip in (
                        ("SIZE", tact["size"], "Hero size"),
                        ("SPEED", str(tact["speed"]), f"Base {tact['base_speed']} + Mod {tact['speed_bonus']}"),
                        ("DISENGAGE", str(tact["disengage"]), f"Base {tact['base_disengage']} + Mod {tact['disengage_bonus']}"),
                        ("STABILITY", str(tact["stability"]), f"Base {tact['base_stability']} + Mod {tact['stability_bonus']}"),
                    ):
                        with ui.column().classes(
                            "items-center p-2 rounded-lg bg-[#141420] border border-slate-700/70 cursor-help"
                        ).tooltip(tip):
                            ui.label(lbl).classes("text-[9px] font-bold text-slate-400")
                            ui.label(val).classes("text-lg font-bold text-white")

                if tact["immunities"] or tact["weaknesses"]:
                    with ui.row().classes("w-full gap-1.5 flex-wrap text-[11px]"):
                        for imm in tact["immunities"]:
                            ui.badge(f"Immune: {imm}", color="green-9")
                        for wk in tact["weaknesses"]:
                            ui.badge(f"Weak: {wk}", color="red-9")

                ui.label("Conditions (click to toggle / cycle Save Ends → EoT → Ongoing → Clear)").classes(
                    "text-[10px] text-slate-400"
                )
                active_map = {c.name: c for c in cs.conditions}
                with ui.row().classes("w-full gap-1.5 flex-wrap"):
                    for cname in DRAW_STEEL_CONDITIONS:
                        active = active_map.get(cname)
                        if active:
                            dur_lbl = _DURATION_LABELS.get(active.duration, active.duration)
                            ui.button(
                                f"{cname} ({dur_lbl})",
                                on_click=lambda n=cname: _toggle_condition(n),
                                color=None,
                            ).props("unelevated dense no-caps size=sm").classes(
                                "bg-rose-800 hover:bg-rose-700 text-white text-[11px] px-2"
                            )
                        else:
                            ui.button(
                                cname,
                                on_click=lambda n=cname: _toggle_condition(n),
                                color=None,
                            ).props("outline dense no-caps size=sm").classes(
                                "text-slate-400 border-slate-700 hover:text-white text-[11px] px-2"
                            )

                if active_map:
                    with ui.row().classes("w-full justify-end"):
                        ui.button(
                            "Clear All Conditions",
                            on_click=lambda: _save({"conditions": []}),
                            color=None,
                        ).props("flat dense no-caps size=sm").classes("text-slate-400 text-[11px]")

    _section()
    return _section
