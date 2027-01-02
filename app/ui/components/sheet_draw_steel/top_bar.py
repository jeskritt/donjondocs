"""
AI Helper Docstring
Purpose: Sticky top bar for Draw Steel hero sheets. Surfaces Hero Name, Ancestry/Level/Echelon/Class, Stamina (Healthy/Winded/Dying color-coded), Recoveries (with quick Catch Breath), Heroic Resource (+/-), Surges (+/-), Victories (+/-), Start Combat / End Combat / Respite actions, and a Rules Reference popup (Power Roll Tiers, Edges/Banes, Move/Maneuver/Main Actions).
Interactions:
- `app.ui.pages.character_sheet`: mounts this top bar when `system_family == draw_steel`.
- `app.ui.components.draw_steel_editor`: edits Hero identity fields.
"""

from __future__ import annotations

from nicegui import ui

from app.schemas.draw_steel import DRAW_STEEL_CLASS_DEFAULTS
from app.ui.components.draw_steel_editor import open_draw_steel_character_editor
from app.ui.components.sheet.helpers import render_pm_adjuster
from app.ui.theme import DIALOG_CARD_STYLE


def _render_draw_steel_top_bar(state, char_id, user, _save, _apply_rest):
    """Build and return the refreshable Draw Steel sticky top bar."""

    async def _edit_identity() -> None:
        cs = state["cs"]
        form = await open_draw_steel_character_editor(
            initial={
                "name": cs.name,
                "hero_class": cs.hero_class,
                "subclass": cs.subclass,
                "ancestry": cs.ancestry,
                "level": cs.level,
                "xp": cs.xp,
                "career": cs.career,
                "heroic_resource_name": cs.heroic_resource_name,
            },
            title="Edit Hero Identity",
            confirm_label="Save",
        )
        if form is None:
            return
        updates: dict = {
            "name": form["name"],
            "hero_class": form["hero_class"],
            "subclass": form["subclass"],
            "ancestry": form["ancestry"],
            "level": form["level"],
            "xp": form["xp"],
            "career": form["career"],
            "heroic_resource_name": form["heroic_resource_name"],
        }
        # If class or level changed, keep base stamina_max aligned when the player
        # hasn't overridden it from the class formula.
        if form["hero_class"] != cs.hero_class or form["level"] != cs.level:
            old_cls = DRAW_STEEL_CLASS_DEFAULTS.get(cs.hero_class)
            new_cls = DRAW_STEEL_CLASS_DEFAULTS.get(form["hero_class"])
            if old_cls and new_cls:
                old_expected = int(old_cls["starting_stamina"]) + (cs.level - 1) * int(old_cls["stamina_per_level"])
                if cs.stamina_max == old_expected:
                    new_expected = int(new_cls["starting_stamina"]) + (form["level"] - 1) * int(new_cls["stamina_per_level"])
                    updates["stamina_max"] = new_expected
                if form["hero_class"] != cs.hero_class and cs.recoveries_max == int(old_cls["recoveries"]):
                    updates["recoveries_max"] = int(new_cls["recoveries"])
                if form["hero_class"] != cs.hero_class:
                    updates["potency_characteristic"] = str(new_cls.get("potency_attr", ""))
        await _save(updates)

    async def _adj_resource(delta: int) -> None:
        cur = int(state["cs"].heroic_resource_current)
        await _save({"heroic_resource_current": max(-20, cur + delta)})

    async def _adj_surges(delta: int) -> None:
        cur = int(state["cs"].surges)
        await _save({"surges": max(0, cur + delta)})

    async def _adj_victories(delta: int) -> None:
        cur = int(state["cs"].victories)
        await _save({"victories": max(0, cur + delta)})

    async def _adj_xp(delta: int) -> None:
        cur = int(state["cs"].xp)
        await _save({"xp": max(0, cur + delta)})

    def _open_end_combat_dialog() -> None:
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-sm p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("End Combat").classes("text-lg font-bold text-white")
            ui.label("Resets Heroic Resource & Surges to 0 and clears EoT / Save Ends conditions.").classes(
                "text-xs text-slate-400"
            )
            add_v = ui.checkbox("Gain +1 Victory from this encounter", value=True).props("dense").classes(
                "text-sm text-amber-200"
            )

            async def _commit() -> None:
                await _apply_rest("end_combat", {"add_victory": bool(add_v.value)})
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("End Combat", on_click=_commit, color=None).props("unelevated no-caps").classes(
                    "bg-rose-600 text-white px-4"
                )
        dlg.open()

    def _open_respite_dialog() -> None:
        cs = state["cs"]
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-sm p-5 gap-3").style(DIALOG_CARD_STYLE):
            ui.label("Take a Respite").classes("text-lg font-bold text-white")
            ui.label(
                f"Restores Stamina & Recoveries to full, converts {cs.victories} Victories → XP "
                f"(new XP: {cs.xp + cs.victories}), resets Heroic Resource & Surges, and refills per-respite card uses."
            ).classes("text-xs text-slate-300 leading-relaxed")

            async def _commit() -> None:
                await _apply_rest("respite", {})
                reload_cards = state.get("reload_cards_deck")
                if callable(reload_cards):
                    await reload_cards()
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Confirm Respite", icon="hotel", on_click=_commit, color=None).props(
                    "unelevated no-caps"
                ).classes("bg-emerald-600 text-white px-4")
        dlg.open()

    def _open_rules_ref() -> None:
        ref = state["vd"].get("rules_reference", {})
        with ui.dialog() as dlg, ui.card().classes("w-full max-w-xl max-h-[85vh] overflow-y-auto p-5 gap-3").style(
            DIALOG_CARD_STYLE
        ):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Draw Steel Quick Reference").classes("text-lg font-bold text-rose-300")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            ui.label("Power Roll Outcomes (2d10 + Characteristic)").classes("text-xs font-bold uppercase text-amber-300")
            for row in ref.get("power_roll_tiers", []):
                with ui.row().classes("w-full items-center gap-2 text-xs"):
                    ui.label(row["range"]).classes("font-bold text-white w-16")
                    ui.label(f"{row['tier']}: {row['note']}").classes("text-slate-300")

            ui.separator().classes("my-1 bg-slate-700")
            ui.label("Edges & Banes").classes("text-xs font-bold uppercase text-amber-300")
            for row in ref.get("edges_banes", []):
                with ui.row().classes("w-full items-center gap-2 text-xs"):
                    ui.label(row["modifier"]).classes("font-bold text-cyan-300 w-36")
                    ui.label(row["effect"]).classes("text-slate-300")

            ui.separator().classes("my-1 bg-slate-700")
            ui.label("On Your Turn (1 Move + 1 Maneuver + 1 Main Action, in any order)").classes(
                "text-xs font-bold uppercase text-amber-300"
            )
            for group, items in (ref.get("turn_actions") or {}).items():
                ui.label(group).classes("text-xs font-bold text-slate-200 mt-1")
                ui.label(" • ".join(items)).classes("text-xs text-slate-400 leading-snug")

            with ui.row().classes("w-full justify-end mt-2"):
                ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")
        dlg.open()

    @ui.refreshable
    def _section():
        top = state["vd"].get("top_bar", {})
        st = top.get("stamina_state", "healthy")
        stam_cls = {
            "healthy": "text-emerald-400",
            "winded": "text-amber-400",
            "dying": "text-red-400",
            "dead": "text-red-600",
        }.get(st, "text-white")

        with ui.row().classes(
            "w-full sticky top-[60px] z-40 p-2 shadow-md bg-opacity-95 border-b border-rose-900/50"
        ).style(
            "background-color: #191624; margin-top: -16px; margin-left: -16px; margin-right: -16px; "
            "padding: 1rem; width: calc(100% + 32px);"
        ):
            with ui.row().classes("w-full flex-wrap items-center justify-between gap-4 px-4"):
                # Identity block
                with ui.column().classes("gap-0"):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.label(top.get("name", "")).classes("text-3xl font-bold text-white")
                        ui.badge(top.get("echelon_label", "1st Echelon"), color="pink-8").classes("text-xs")
                        ui.button(icon="edit", on_click=_edit_identity, color=None).props(
                            "flat round dense"
                        ).classes("text-slate-400").tooltip("Edit Hero Name / Class / Level / Ancestry")
                    ui.label(
                        f"{top.get('ancestry', '')} • Lvl {top.get('level', 1)} {top.get('class_display', '')}"
                    ).classes("text-sm text-slate-400")

                # Live tactical counters
                with ui.row().classes("gap-5 items-center flex-wrap"):
                    # STAMINA
                    with ui.column().classes("items-center gap-0"):
                        ui.label(f"STAMINA ({top.get('stamina_label', 'Healthy')})").classes("text-[10px] text-slate-400")
                        temp_str = f" +{top['stamina_temp']}" if top.get("stamina_temp") else ""
                        ui.label(f"{top.get('stamina_current', 0)}/{top.get('stamina_max', 1)}{temp_str}").classes(
                            f"text-2xl font-bold {stam_cls}"
                        )

                    # RECOVERIES
                    with ui.column().classes("items-center gap-0"):
                        ui.label("RECOVERIES").classes("text-[10px] text-slate-400")
                        ui.label(
                            f"{top.get('recoveries_current', 0)}/{top.get('recoveries_max', 0)}"
                        ).classes("text-2xl font-bold text-sky-300").tooltip(
                            f"Recovery Value: +{top.get('recovery_value', 1)} Stamina"
                        )

                    # HEROIC RESOURCE
                    with ui.column().classes("items-center gap-0"):
                        ui.label(str(top.get("heroic_resource_name", "RESOURCE")).upper()).classes(
                            "text-[10px] text-rose-300"
                        )
                        with ui.row().classes("items-center gap-1"):
                            ui.label(str(top.get("heroic_resource_current", 0))).classes(
                                "text-2xl font-bold text-white"
                            )
                            render_pm_adjuster(
                                _adj_resource,
                                minus_tooltip="Spend Heroic Resource",
                                plus_tooltip="Gain Heroic Resource",
                            )

                    # SURGES
                    with ui.column().classes("items-center gap-0"):
                        ui.label("SURGES").classes("text-[10px] text-amber-300")
                        with ui.row().classes("items-center gap-1"):
                            ui.label(str(top.get("surges", 0))).classes("text-2xl font-bold text-amber-300").tooltip(
                                f"1 Surge = +{top.get('surge_damage', 1)} dmg • 2 Surges = +1 Potency"
                            )
                            render_pm_adjuster(_adj_surges, minus_tooltip="Spend Surge", plus_tooltip="Gain Surge")

                    # VICTORIES
                    with ui.column().classes("items-center gap-0"):
                        ui.label("VICTORIES").classes("text-[10px] text-emerald-300")
                        with ui.row().classes("items-center gap-1"):
                            ui.label(str(top.get("victories", 0))).classes("text-2xl font-bold text-emerald-300")
                            render_pm_adjuster(_adj_victories, minus_tooltip="-1 Victory", plus_tooltip="+1 Victory")

                    # XP
                    xp_val = int(top.get("xp", 0) or 0)
                    xp_next = top.get("xp_next_level")
                    xp_tip = (
                        f"Next Level (Lvl {int(top.get('level', 1)) + 1}) at {xp_next} XP"
                        + (f" ({max(0, xp_next - xp_val)} to go)" if xp_val < xp_next else " — Ready to Level Up!")
                        if xp_next is not None
                        else "Maximum Level (10)"
                    )
                    with ui.column().classes("items-center gap-0"):
                        ui.label("XP").classes("text-[10px] text-indigo-300")
                        with ui.row().classes("items-center gap-1"):
                            xp_txt = f"{xp_val}/{xp_next}" if xp_next is not None else str(xp_val)
                            ui.label(xp_txt).classes("text-2xl font-bold text-indigo-300 cursor-help").tooltip(xp_tip)
                            render_pm_adjuster(_adj_xp, minus_tooltip="-1 XP", plus_tooltip="+1 XP")

                # Turn / Session actions
                with ui.row().classes("gap-1.5 items-center flex-wrap"):
                    ui.button(
                        "Start Combat",
                        icon="play_arrow",
                        on_click=lambda: _apply_rest("start_combat", {}),
                        color=None,
                    ).props("flat dense no-caps").classes("text-rose-300").tooltip(
                        "Set Heroic Resource equal to current Victories"
                    )
                    ui.button(
                        "End Combat",
                        icon="stop",
                        on_click=_open_end_combat_dialog,
                        color=None,
                    ).props("flat dense no-caps").classes("text-amber-300").tooltip(
                        "Reset Heroic Resource & Surges and optionally gain +1 Victory"
                    )
                    ui.button(
                        "Respite",
                        icon="hotel",
                        on_click=_open_respite_dialog,
                        color=None,
                    ).props("flat dense no-caps").classes("text-emerald-300").tooltip(
                        "Full heal, convert Victories to XP, refill Recoveries"
                    )
                    ui.button(
                        "Rules Ref",
                        icon="menu_book",
                        on_click=_open_rules_ref,
                        color=None,
                    ).props("outline dense no-caps").classes("text-slate-200 border-slate-600 px-2")

    _section()
    return _section
