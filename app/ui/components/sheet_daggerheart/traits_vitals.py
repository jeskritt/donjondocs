"""
AI Helper Docstring
Purpose: Daggerheart Character tab core panels — 6 Character Traits (Agility, Strength, Finesse, Instinct, Presence, Knowledge with tier-mark dots), auto-calculated Minor/Major/Severe Damage Thresholds + interactive "Take Damage" modal (with 1-click Armor Slot severity reduction), clickable upward-marked pip tracks for HP, Stress (Vulnerable alert at max), Armor Slots, and Hope/Scars, plus Conditions strip (`Hidden`, `Restrained`, `Vulnerable` + custom).
Interactions:
- `app.schemas.daggerheart`: `DAGGERHEART_TRAITS`, `DAGGERHEART_CONDITIONS`.
- `app.builders.daggerheart.evaluate_damage_severity`: live damage severity calculation.
- Uses `character_sheet.py`'s `_save()`.
"""

from __future__ import annotations

from nicegui import context as nicegui_context, ui

from app.builders.daggerheart import evaluate_damage_severity
from app.schemas.daggerheart import DAGGERHEART_CONDITIONS, DAGGERHEART_TRAITS
from app.ui.theme import DIALOG_CARD_STYLE


def _render_daggerheart_traits_and_vitals(state, char_id, user, _save):
    """Render the 6 Character Traits card + Damage Thresholds / Vitals / Hope & Scars / Conditions card."""

    def _open_traits_dialog() -> None:
        cs = state["cs"]
        inputs: dict[str, ui.number] = {}
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Character Traits").classes("text-lg font-bold text-white")
            ui.label("Base traits (standard array: +2, +1, +1, 0, 0, −1). Equipment modifiers apply automatically.").classes(
                "text-xs text-slate-400"
            )
            with ui.element("div").classes("w-full grid grid-cols-2 sm:grid-cols-3 gap-2"):
                for key, label, _kw in DAGGERHEART_TRAITS:
                    inputs[key] = ui.number(
                        label,
                        value=int(getattr(cs, key, 0)),
                        min=-5,
                        max=15,
                        step=1,
                    ).props("dense outlined dark").classes("w-full")

            async def _commit() -> None:
                await _save({k: int(inp.value or 0) for k, inp in inputs.items()})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-purple-600 text-white px-4"
                )
        dlg.open()

    async def _toggle_trait_mark(trait_key: str) -> None:
        cs = state["cs"]
        cur = list(cs.marked_traits or [])
        if trait_key in cur:
            cur = [t for t in cur if t != trait_key]
        else:
            cur.append(trait_key)
        await _save({"marked_traits": cur})

    def _open_vitals_edit_dialog() -> None:
        cs = state["cs"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-lg p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Edit Defenses, Vitals & Scars").classes("text-lg font-bold text-white")
            ui.label(
                "Passive bonuses/penalties from equipped armor & weapons apply automatically; use bonus fields for class, card, or misc adjustments."
            ).classes("text-[11px] text-slate-400 -mt-1")
            with ui.row().classes("w-full gap-2"):
                ev_b = ui.number("Base Evasion", value=cs.evasion_base, min=0, max=40, step=1).props("dense outlined dark").classes("flex-1")
                ev_m = ui.number("Evasion Bonus", value=cs.evasion_bonus, min=-10, max=20, step=1).props("dense outlined dark").classes("flex-1")
                arm_b = ui.number("Armor Score Bonus", value=cs.armor_score_bonus, min=-12, max=12, step=1).props("dense outlined dark").classes("flex-1")

            with ui.row().classes("w-full gap-2"):
                hp_mx = ui.number("Max Hit Points", value=cs.hp_max, min=1, max=30, step=1).props("dense outlined dark").classes("flex-1")
                st_mx = ui.number("Max Stress", value=cs.stress_max, min=1, max=30, step=1).props("dense outlined dark").classes("flex-1")
                scars_in = ui.number("Scars (Crossed Hope)", value=cs.scars, min=0, max=6, step=1).props("dense outlined dark").classes("flex-1")

            with ui.row().classes("w-full gap-2"):
                maj_b = ui.number("Major Threshold Bonus", value=cs.major_threshold_bonus, min=-20, max=50, step=1).props("dense outlined dark").classes("flex-1")
                sev_b = ui.number("Severe Threshold Bonus", value=cs.severe_threshold_bonus, min=-20, max=50, step=1).props("dense outlined dark").classes("flex-1")

            async def _commit() -> None:
                sc = max(0, min(6, int(scars_in.value or 0)))
                hope_cap = max(0, 6 - sc)
                await _save(
                    {
                        "evasion_base": max(0, int(ev_b.value or 0)),
                        "evasion_bonus": int(ev_m.value or 0),
                        "armor_score_bonus": int(arm_b.value or 0),
                        "hp_max": max(1, int(hp_mx.value or 1)),
                        "hp_marked": min(int(cs.hp_marked), max(1, int(hp_mx.value or 1))),
                        "stress_max": max(1, int(st_mx.value or 1)),
                        "stress_marked": min(int(cs.stress_marked), max(1, int(st_mx.value or 1))),
                        "scars": sc,
                        "hope_current": min(int(cs.hope_current), hope_cap),
                        "major_threshold_bonus": int(maj_b.value or 0),
                        "severe_threshold_bonus": int(sev_b.value or 0),
                    }
                )
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Save", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-purple-600 text-white px-4"
                )
        dlg.open()

    def _open_take_damage_dialog() -> None:
        v = state["vd"]["vitals"]
        cs = state["cs"]
        major = int(v["major_threshold"])
        severe = int(v["severe_threshold"])
        can_armor = int(v["armor_remaining"]) > 0

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Take Incoming Damage").classes("text-lg font-bold text-white")
            ui.label(
                f"Thresholds: Minor (< {major}) = 1 HP • Major ({major}–{severe - 1}) = 2 HP • Severe ({severe}+) = 3 HP"
            ).classes("text-xs text-slate-400")

            dmg_in = ui.number("Incoming Damage", value=major, min=0, max=500, step=1).props(
                "dense outlined dark autofocus"
            ).classes("w-full")

            use_armor_chk = ui.checkbox(
                f"Mark 1 Armor Slot to reduce severity by 1 threshold ({v['armor_remaining']} slots left)",
                value=False,
            ).props("dense").classes("text-xs text-sky-200")
            if not can_armor:
                use_armor_chk.disable()

            preview_lbl = ui.label("").classes(
                "text-sm font-bold text-amber-200 bg-slate-900/80 border border-slate-700 rounded p-2.5 w-full text-center"
            )

            def _refresh_preview() -> None:
                raw = int(dmg_in.value or 0)
                ev = evaluate_damage_severity(raw, major, severe)
                if use_armor_chk.value and can_armor:
                    sev_lbl = ev["reduced_severity"]
                    hp_loss = ev["reduced_hp_loss"]
                    preview_lbl.set_text(
                        f"{ev['severity']} → {sev_lbl} (Armor Used): Mark {hp_loss} HP & 1 Armor Slot"
                    )
                else:
                    preview_lbl.set_text(f"{ev['severity']} Damage: Mark {ev['hp_loss']} Hit Point(s)")

            _refresh_preview()
            dmg_in.on_value_change(lambda _: _refresh_preview())
            use_armor_chk.on_value_change(lambda _: _refresh_preview())

            async def _apply() -> None:
                raw = int(dmg_in.value or 0)
                ev = evaluate_damage_severity(raw, major, severe)
                use_arm = bool(use_armor_chk.value) and can_armor
                hp_loss = int(ev["reduced_hp_loss"] if use_arm else ev["hp_loss"])
                updates: dict = {"hp_marked": min(int(cs.hp_max), int(cs.hp_marked) + hp_loss)}
                if use_arm:
                    updates["armor_slots_marked"] = min(int(v["armor_score"]), int(cs.armor_slots_marked) + 1)
                await _save(updates)
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Apply Damage", icon="shield", on_click=_apply, color=None).props(
                    "unelevated no-caps"
                ).classes("bg-rose-600 hover:bg-rose-500 text-white px-4")
        dlg.open()

    async def _set_slot_track(field: str, clicked_idx: int, current_val: int, max_val: int) -> None:
        """Click-to-mark pip box: clicking the current highest marked box unmarks it; otherwise marks up to that box."""
        target = clicked_idx if clicked_idx == current_val - 1 else clicked_idx + 1
        await _save({field: max(0, min(max_val, target))})

    async def _toggle_std_condition(name: str) -> None:
        cs = state["cs"]
        existing = [c.model_dump() for c in (cs.conditions or [])]
        if any(c["name"].lower() == name.lower() for c in existing):
            existing = [c for c in existing if c["name"].lower() != name.lower()]
        else:
            existing.append({"name": name, "is_temporary": True, "note": ""})
        await _save({"conditions": existing})

    def _open_custom_condition_dialog() -> None:
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-sm p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Add Special Condition").classes("text-base font-bold text-white")
            nm_in = ui.input("Condition", placeholder="e.g. Cloaked, Hexed, Marked for Death, Drained").props(
                "dense outlined dark autofocus"
            ).classes("w-full")
            temp_chk = ui.checkbox("Temporary (clears on move or Long Rest)", value=True).props("dense").classes(
                "text-xs text-slate-300"
            )

            async def _commit() -> None:
                val = (nm_in.value or "").strip()
                if not val:
                    return
                cs = state["cs"]
                cur = [c.model_dump() for c in (cs.conditions or [])]
                if not any(c["name"].lower() == val.lower() for c in cur):
                    cur.append({"name": val, "is_temporary": bool(temp_chk.value), "note": ""})
                await _save({"conditions": cur})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Add", on_click=_commit, color=None).props("unelevated no-caps").classes("bg-purple-600 text-white px-4")
        dlg.open()

    @ui.refreshable
    def _section():
        cs = state["cs"]
        vd = state["vd"]
        v = vd["vitals"]

        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-12 gap-4 items-start"):
            # Left (5 cols): 6 Character Traits
            with ui.card().classes("lg:col-span-5 w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Character Traits").classes("text-base font-bold text-white")
                    ui.button("Edit Traits", icon="edit", on_click=_open_traits_dialog, color=None).props(
                        "flat dense no-caps size=sm"
                    ).classes("text-purple-300")

                with ui.element("div").classes("w-full grid grid-cols-2 sm:grid-cols-3 gap-2.5"):
                    for tr in vd["traits"]:
                        is_marked = bool(tr["marked"])
                        eq_bonus = int(tr.get("equip_bonus") or 0)
                        tr_tip = tr.get("tooltip") or ""
                        card = ui.card().classes(
                            "p-2.5 gap-1 items-center text-center bg-[#141420] border "
                            + ("border-purple-500/80" if is_marked else "border-slate-700/70")
                            + (" cursor-help" if tr_tip else "")
                        )
                        if tr_tip:
                            card.tooltip(tr_tip)
                        with card:
                            with ui.row().classes("w-full items-center justify-between"):
                                ui.label(tr["label"].upper()).classes("text-[10px] font-bold tracking-wider text-slate-300")
                                ui.button(
                                    icon="check_circle" if is_marked else "radio_button_unchecked",
                                    on_click=lambda k=tr["key"]: _toggle_trait_mark(k),
                                    color=None,
                                ).props("flat round dense size=xs").classes(
                                    "text-purple-400" if is_marked else "text-slate-600 hover:text-slate-300"
                                ).tooltip("Mark trait for current Tier advancement")
                            val_cls = "text-2xl font-extrabold leading-none my-0.5 " + (
                                "text-emerald-300 underline decoration-dotted decoration-emerald-400/70 underline-offset-4"
                                if eq_bonus > 0
                                else (
                                    "text-rose-300 underline decoration-dotted decoration-rose-400/70 underline-offset-4"
                                    if eq_bonus < 0
                                    else "text-white"
                                )
                            )
                            ui.label(tr["display"]).classes(val_cls)
                            ui.label(tr["keywords"]).classes("text-[9px] text-slate-400 leading-tight")

            # Right (7 cols): Damage Thresholds, HP, Stress, Armor Slots, Hope & Scars, Conditions
            with ui.card().classes("lg:col-span-7 w-full p-4 gap-3 bg-[#1a1a28] border border-slate-700/70"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                    ui.label("Damage, Health & Hope").classes("text-base font-bold text-white")
                    with ui.row().classes("items-center gap-1.5"):
                        ui.button(
                            "Take Damage",
                            icon="local_fire_department",
                            on_click=_open_take_damage_dialog,
                            color=None,
                        ).props("unelevated dense no-caps size=sm").classes("bg-rose-600 hover:bg-rose-500 text-white px-2.5")
                        ui.button(
                            "Edit Max / Scars",
                            icon="tune",
                            on_click=_open_vitals_edit_dialog,
                            color=None,
                        ).props("flat dense no-caps size=sm").classes("text-slate-300")

                # Auto-calculated Minor / Major / Severe Threshold Bar
                maj_tip = v.get("major_threshold_tooltip") or ""
                sev_tip = v.get("severe_threshold_tooltip") or ""
                has_eq_thresh = bool(v.get("has_threshold_equip_mod"))
                with ui.row().classes(
                    "w-full items-center justify-between gap-2 p-2.5 rounded-lg bg-[#12121d] border border-slate-800 flex-wrap"
                ):
                    minor_col = ui.column().classes("items-center gap-0 flex-1 min-w-[85px] cursor-help")
                    if maj_tip:
                        minor_col.tooltip(f"Below Major ({maj_tip})")
                    with minor_col:
                        ui.label("MINOR").classes("text-[10px] font-bold text-slate-400")
                        ui.label(f"< {v['major_threshold']}").classes("text-sm font-bold text-slate-200")
                        ui.label("Mark 1 HP").classes("text-[10px] text-slate-500")
                    ui.label("|").classes("text-slate-700")
                    major_col = ui.column().classes("items-center gap-0 flex-1 min-w-[85px] cursor-help")
                    if maj_tip:
                        major_col.tooltip(maj_tip)
                    with major_col:
                        ui.label("MAJOR").classes("text-[10px] font-bold text-amber-400")
                        maj_val_cls = "text-sm font-bold text-amber-200" + (
                            " underline decoration-dotted decoration-amber-400/80 underline-offset-4" if has_eq_thresh else ""
                        )
                        ui.label(f"{v['major_threshold']} – {v['severe_threshold'] - 1}").classes(maj_val_cls)
                        ui.label("Mark 2 HP").classes("text-[10px] text-amber-400/80")
                    ui.label("|").classes("text-slate-700")
                    severe_col = ui.column().classes("items-center gap-0 flex-1 min-w-[85px] cursor-help")
                    if sev_tip:
                        severe_col.tooltip(sev_tip)
                    with severe_col:
                        ui.label("SEVERE").classes("text-[10px] font-bold text-rose-400")
                        sev_val_cls = "text-sm font-bold text-rose-200" + (
                            " underline decoration-dotted decoration-rose-400/80 underline-offset-4" if has_eq_thresh else ""
                        )
                        ui.label(f"{v['severe_threshold']}+").classes(sev_val_cls)
                        ui.label("Mark 3 HP").classes("text-[10px] text-rose-400/80")
                    if v["unarmored"]:
                        ui.badge("Unarmored", color="blue-grey-8").classes("text-[10px]")

                # Clickable Pip Tracks: HP Marked, Stress Marked, Armor Slots
                def _pip_track(
                    title: str,
                    field: str,
                    marked: int,
                    maximum: int,
                    filled_cls: str,
                    sub_label: str,
                    tooltip_text: str = "",
                ) -> None:
                    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                        lbl_row = ui.row().classes(
                            "items-center gap-2 min-w-[140px]" + (" cursor-help" if tooltip_text else "")
                        )
                        if tooltip_text:
                            lbl_row.tooltip(tooltip_text)
                        with lbl_row:
                            ui.label(title).classes("text-xs font-bold text-slate-200")
                            cnt_cls = "text-xs font-semibold text-slate-300" + (
                                " underline decoration-dotted decoration-sky-400/70 underline-offset-2"
                                if tooltip_text
                                else ""
                            )
                            ui.label(f"{marked} / {maximum}").classes(cnt_cls)
                            ui.label(f"({sub_label})").classes("text-[11px] text-slate-400")
                        with ui.row().classes("items-center gap-1 flex-wrap"):
                            if maximum <= 0:
                                ui.label("No slots (equip armor)").classes("text-[11px] italic text-slate-500")
                            for i in range(maximum):
                                is_on = i < marked
                                ui.button(
                                    on_click=lambda idx=i, f=field, m=marked, mx=maximum: _set_slot_track(f, idx, m, mx),
                                    color=None,
                                ).props("unelevated dense").classes(
                                    f"w-6 h-6 min-w-0 p-0 rounded border transition-colors "
                                    + (filled_cls if is_on else "bg-slate-900 border-slate-600 hover:border-slate-400")
                                )

                _pip_track(
                    "Hit Points",
                    "hp_marked",
                    v["hp_marked"],
                    v["hp_max"],
                    "bg-rose-600 border-rose-400",
                    "Death Move!" if v["hp_full"] else f"{v['hp_remaining']} left",
                )
                _pip_track(
                    "Stress",
                    "stress_marked",
                    v["stress_marked"],
                    v["stress_max"],
                    "bg-amber-600 border-amber-400",
                    "Vulnerable!" if v["stress_full"] else f"{v['stress_remaining']} left",
                )
                _pip_track(
                    "Armor Slots",
                    "armor_slots_marked",
                    v["armor_marked"],
                    v["armor_score"],
                    "bg-sky-600 border-sky-400",
                    f"{v['armor_remaining']} left",
                    tooltip_text=v.get("armor_score_tooltip") or "",
                )

                # Hope & Scars 6-Slot Bar (+ optional 7th slot from Companion's Light in the Dark)
                hope_total_slots = int(v.get("hope_total_slots") or 6)
                light_in_dark = bool(v.get("hope_light_in_the_dark"))
                with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap pt-1 border-t border-slate-800"):
                    with ui.row().classes("items-center gap-2 min-w-[140px]"):
                        ui.label("Hope").classes("text-xs font-bold text-amber-300")
                        ui.label(f"{v['hope_current']} / {v['hope_max']}").classes("text-xs font-semibold text-amber-200")
                        if light_in_dark:
                            ui.badge("+1 Companion", color="emerald-9").classes("text-[10px]").tooltip(
                                "Light in the Dark (Ranger Companion Training): +1 Hope slot"
                            )
                        if v["scars"] > 0:
                            ui.badge(f"{v['scars']} Scar" + ("s" if v["scars"] != 1 else ""), color="red-10").classes("text-[10px]")
                    with ui.row().classes("items-center gap-1.5"):
                        for i in range(hope_total_slots):
                            is_scarred = i >= v["hope_max"]
                            is_filled = not is_scarred and i < v["hope_current"]
                            is_bonus_slot = light_in_dark and i == hope_total_slots - 1
                            if is_scarred:
                                ui.button(icon="close", color=None).props("flat dense disable").classes(
                                    "w-7 h-7 min-w-0 p-0 rounded bg-red-950/60 border border-red-800 text-red-400"
                                ).tooltip("Scarred Hope slot (permanently crossed out)")
                            else:
                                h_btn = ui.button(
                                    icon="auto_awesome" if is_filled else "",
                                    on_click=lambda idx=i, cur=v["hope_current"], mx=v["hope_max"]: _set_slot_track(
                                        "hope_current", idx, cur, mx
                                    ),
                                    color=None,
                                ).props("unelevated dense size=xs").classes(
                                    "w-7 h-7 min-w-0 p-0 rounded border transition-colors "
                                    + (
                                        "bg-amber-500 border-emerald-300 text-slate-950"
                                        if (is_filled and is_bonus_slot)
                                        else (
                                            "bg-amber-500 border-amber-300 text-slate-950"
                                            if is_filled
                                            else (
                                                "bg-slate-900 border-emerald-600/80 text-slate-600 hover:border-emerald-400"
                                                if is_bonus_slot
                                                else "bg-slate-900 border-amber-700/60 text-slate-600 hover:border-amber-400"
                                            )
                                        )
                                    )
                                )
                                if is_bonus_slot:
                                    h_btn.tooltip("Light in the Dark (+1 Hope slot from Ranger Companion)")

                # Conditions Row
                active_conds = list(cs.conditions or [])
                active_names = {c.name.lower() for c in active_conds}
                with ui.row().classes("w-full items-center gap-1.5 flex-wrap pt-1 border-t border-slate-800"):
                    ui.label("Conditions:").classes("text-[11px] font-semibold text-slate-400 mr-1")
                    for cname in DAGGERHEART_CONDITIONS:
                        is_on = cname.lower() in active_names
                        ui.button(
                            cname,
                            on_click=lambda n=cname: _toggle_std_condition(n),
                            color=None,
                        ).props("dense no-caps size=xs").classes(
                            "px-2 rounded border "
                            + (
                                "bg-rose-700 border-rose-400 text-white font-bold"
                                if is_on
                                else "bg-slate-900 border-slate-700 text-slate-400 hover:text-slate-200"
                            )
                        )
                    for cond in active_conds:
                        if cond.name.lower() not in {x.lower() for x in DAGGERHEART_CONDITIONS}:
                            ui.button(
                                f"{cond.name} ×",
                                on_click=lambda n=cond.name: _toggle_std_condition(n),
                                color=None,
                            ).props("dense no-caps size=xs").classes(
                                "px-2 rounded bg-purple-800 border border-purple-500 text-white font-semibold"
                            )
                    ui.button(
                        "+ Custom",
                        on_click=_open_custom_condition_dialog,
                        color=None,
                    ).props("flat dense no-caps size=xs").classes("text-slate-400 hover:text-white")

    _section()
    return _section
