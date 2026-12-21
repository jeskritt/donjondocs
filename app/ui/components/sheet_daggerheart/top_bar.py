"""
AI Helper Docstring
Purpose: Sticky top bar for Daggerheart (Core + Hope & Fear) character sheets. Displays Name, Pronouns, Heritage (Community • Ancestry • optional Transformation), Class/Subclass/Level/Tier, Domain pills, live Evasion, Armor Slots, HP Marked (with remaining), Stress Marked (with Vulnerable warning), Hope (+/-), Short Rest & Long Rest interactive 2-Downtime-Move dialogs, and an inline Daggerheart Rules Reference popup.
Interactions:
- `app.ui.pages.character_sheet`: mounts this top bar when `system_family == daggerheart`.
- `app.ui.components.daggerheart_editor`: edits character identity.
"""

from __future__ import annotations

from nicegui import context as nicegui_context, ui

from app.schemas.daggerheart import DAGGERHEART_CLASS_DEFAULTS
from app.ui.components.daggerheart_editor import open_daggerheart_character_editor
from app.ui.theme import DIALOG_CARD_STYLE, notify_error


def _render_daggerheart_top_bar(state, char_id, user, _save, _apply_rest):
    """Build and return the refreshable Daggerheart sticky top bar."""

    async def _edit_identity() -> None:
        cs = state["cs"]
        form = await open_daggerheart_character_editor(
            initial={
                "name": cs.name,
                "pronouns": cs.pronouns,
                "level": cs.level,
                "hero_class": cs.hero_class,
                "subclass": cs.subclass,
                "ancestry": cs.ancestry,
                "mixed_ancestry": cs.mixed_ancestry,
                "community": cs.community,
                "transformation": cs.transformation,
                "multiclass_class": cs.multiclass_class,
                "multiclass_subclass": cs.multiclass_subclass,
                "multiclass_domain": cs.multiclass_domain,
            },
            title="Edit Daggerheart Character",
            confirm_label="Save",
        )
        if form is None:
            return
        updates: dict = dict(form)
        if form["hero_class"] != cs.hero_class:
            new_cls = DAGGERHEART_CLASS_DEFAULTS.get(form["hero_class"])
            old_cls = DAGGERHEART_CLASS_DEFAULTS.get(cs.hero_class)
            if new_cls:
                updates["domains"] = list(new_cls.get("domains") or [])
                updates["hope_feature_name"] = str(new_cls.get("hope_feature_name") or "")
                updates["hope_feature_md"] = str(new_cls.get("hope_feature_md") or "")
                updates["class_feature_md"] = str(new_cls.get("class_feature_md") or "")
                if old_cls and cs.evasion_base == int(old_cls.get("starting_evasion", 10)):
                    updates["evasion_base"] = int(new_cls.get("starting_evasion", 10))
                if old_cls and cs.hp_max == int(old_cls.get("starting_hp", 6)):
                    updates["hp_max"] = int(new_cls.get("starting_hp", 6))
                if not cs.class_resource_name:
                    updates["class_resource_name"] = str(new_cls.get("class_resource_name") or "")
                    updates["class_resource_max"] = int(new_cls.get("class_resource_max") or 0)
                    if int(new_cls.get("class_resource_start") or 0) and int(cs.class_resource_current) == 0:
                        updates["class_resource_current"] = int(new_cls.get("class_resource_start") or 0)
                if not cs.class_resource_die:
                    updates["class_resource_die_label"] = str(new_cls.get("class_resource_die_label") or "")
                    updates["class_resource_die"] = str(new_cls.get("class_resource_die") or "")
        if form["hero_class"] != cs.hero_class or form["subclass"] != cs.subclass:
            new_cls = DAGGERHEART_CLASS_DEFAULTS.get(form["hero_class"], {})
            sc_map = dict(new_cls.get("spellcast_by_subclass") or {})
            if form["subclass"] in sc_map:
                updates["spellcast_trait"] = str(sc_map[form["subclass"]])
            if (
                str(form.get("subclass") or "").strip().lower() == "martial artist"
                and not cs.class_resource_name
                and not updates.get("class_resource_name")
            ):
                updates["class_resource_name"] = "Focus"
                updates["class_resource_max"] = 6
        # Auto-enable Beastbound Ranger Companion panel when selecting Beastbound (main or multiclass)
        is_now_beastbound = (
            str(form.get("subclass") or "").strip().lower() == "beastbound"
            or str(form.get("multiclass_subclass") or "").strip().lower() == "beastbound"
        )
        if is_now_beastbound and not cs.companion.enabled:
            comp_upd = cs.companion.model_dump()
            comp_upd["enabled"] = True
            if not comp_upd.get("experiences"):
                comp_upd["experiences"] = [
                    {"id": "comp-exp-1", "name": "Experience 1", "modifier": 2},
                    {"id": "comp-exp-2", "name": "Experience 2", "modifier": 2},
                ]
            updates["companion"] = comp_upd
        await _save(updates)

    async def _adj_hope(delta: int) -> None:
        cs = state["cs"]
        hope_max = int(state["vd"]["top_bar"]["hope_max"])
        nxt = max(0, min(hope_max, int(cs.hope_current) + delta))
        await _save({"hope_current": nxt})

    def _open_rest_dialog(kind: str) -> None:
        cs = state["cs"]
        tier = int(state["vd"]["top_bar"]["tier"])
        is_short = kind == "short"

        if is_short:
            move_opts = {
                "tend_wounds": f"Tend to Wounds (clear 1d4 + {tier} HP)",
                "clear_stress": f"Clear Stress (clear 1d4 + {tier} Stress)",
                "repair_armor": f"Repair Armor (clear 1d4 + {tier} Armor Slots)",
                "prepare": "Prepare (+1 Hope)",
                "prepare_party": "Prepare with Allies (+2 Hope)",
            }
            default_m1, default_m2 = "tend_wounds", "clear_stress"
        else:
            move_opts = {
                "tend_all_wounds": "Tend to All Wounds (clear ALL HP)",
                "clear_all_stress": "Clear All Stress (clear ALL Stress)",
                "repair_all_armor": "Repair All Armor (clear ALL Armor Slots)",
                "prepare": "Prepare (+1 Hope)",
                "prepare_party": "Prepare with Allies (+2 Hope)",
                "work_project": "Work on a Project (narrative countdown)",
            }
            default_m1, default_m2 = "tend_all_wounds", "clear_all_stress"

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-md p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            ui.label("Short Rest — Pick 2 Downtime Moves" if is_short else "Long Rest — Pick 2 Downtime Moves").classes(
                "text-lg font-bold text-white"
            )
            if is_short and cs.short_rests_since_long >= 3:
                ui.label(
                    "Heads up: You have already taken 3 short rests since your last long rest. By official rules your next rest must be a Long Rest!"
                ).classes("text-xs text-amber-300 bg-amber-950/50 border border-amber-700/60 rounded p-2")
            else:
                ui.label(
                    "Each PC chooses up to 2 downtime moves (you may pick the same move twice). You may also swap Domain Cards between Loadout & Vault for free!"
                ).classes("text-xs text-slate-400")

            m1 = ui.select(options=move_opts, value=default_m1, label="Downtime Move 1").props(
                "dense outlined dark"
            ).classes("w-full")
            m2 = ui.select(options=move_opts, value=default_m2, label="Downtime Move 2").props(
                "dense outlined dark"
            ).classes("w-full")

            roll_hp = roll_stress = roll_armor = None
            if is_short:
                ui.label(
                    f"Optional: enter your rolled 1d4 + {tier} totals (defaults to {2 + tier} average):"
                ).classes("text-[11px] text-slate-400 mt-1")
                with ui.row().classes("w-full gap-2"):
                    roll_hp = ui.number("HP Cleared", value=2 + tier, min=0, max=20, step=1).props(
                        "dense outlined dark"
                    ).classes("flex-1")
                    roll_stress = ui.number("Stress Cleared", value=2 + tier, min=0, max=20, step=1).props(
                        "dense outlined dark"
                    ).classes("flex-1")
                    roll_armor = ui.number("Armor Repaired", value=2 + tier, min=0, max=20, step=1).props(
                        "dense outlined dark"
                    ).classes("flex-1")

            async def _commit() -> None:
                opts: dict = {"moves": [str(m1.value), str(m2.value)]}
                if is_short:
                    opts["tend_wounds_roll"] = int(roll_hp.value or 0) if roll_hp else (2 + tier)
                    opts["clear_stress_roll"] = int(roll_stress.value or 0) if roll_stress else (2 + tier)
                    opts["repair_armor_roll"] = int(roll_armor.value or 0) if roll_armor else (2 + tier)
                try:
                    await _apply_rest(kind, opts)
                except Exception as exc:
                    notify_error(str(exc))
                    return
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button(
                    "Finish Short Rest" if is_short else "Finish Long Rest",
                    icon="hotel",
                    on_click=_commit,
                    color=None,
                ).props("unelevated no-caps").classes("bg-purple-600 hover:bg-purple-500 text-white px-4")
        dlg.open()

    def _open_rules_ref() -> None:
        ref = state["vd"]["rules_reference"]
        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[88vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Daggerheart Quick Rules Reference").classes("text-lg font-bold text-white")
                ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

            ui.label("Duality Dice Outcomes (2d12: Hope + Fear)").classes("text-xs font-bold uppercase tracking-wider text-purple-300")
            for row in ref["duality_outcomes"]:
                with ui.row().classes("w-full items-start gap-2 bg-slate-900/70 rounded p-2 border border-slate-800"):
                    ui.label(row["outcome"]).classes("text-xs font-bold text-amber-300 w-36 shrink-0")
                    ui.label(row["rule"]).classes("text-xs text-slate-200 flex-1")

            ui.label("Spending Hope").classes("text-xs font-bold uppercase tracking-wider text-amber-300 mt-1")
            for line in ref["hope_uses"]:
                ui.label(f"• {line}").classes("text-xs text-slate-300")

            ui.label("Ranges").classes("text-xs font-bold uppercase tracking-wider text-cyan-300 mt-1")
            with ui.column().classes("w-full gap-1"):
                for r in ref["ranges"]:
                    ui.label(f"• {r['range']}: {r['desc']}").classes("text-xs text-slate-300")

            ui.label("Death Moves (When Final HP Is Marked)").classes("text-xs font-bold uppercase tracking-wider text-rose-300 mt-1")
            for dm in ref["death_moves"]:
                with ui.row().classes("w-full items-start gap-2 bg-rose-950/30 rounded p-2 border border-rose-900/50"):
                    ui.label(dm["move"]).classes("text-xs font-bold text-rose-300 w-28 shrink-0")
                    ui.label(dm["desc"]).classes("text-xs text-slate-200 flex-1")

            with ui.row().classes("w-full justify-end mt-2"):
                ui.button("Close", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")
        dlg.open()

    @ui.refreshable
    def _top_bar():
        top = state["vd"]["top_bar"]
        hp_color = "text-rose-400" if top["hp_full"] else ("text-amber-300" if top["hp_marked"] > 0 else "text-emerald-300")
        stress_color = "text-rose-400" if top["stress_full"] else ("text-amber-300" if top["stress_marked"] > 0 else "text-cyan-300")

        with ui.row().classes(
            "w-full sticky top-[60px] z-40 p-2 shadow-md bg-opacity-95 border-b border-slate-700"
        ).style(
            "background-color: #1a1829; margin-top: -16px; margin-left: -16px; margin-right: -16px; "
            "padding: 0.9rem 1.25rem; width: calc(100% + 32px);"
        ):
            with ui.row().classes("w-full flex-wrap items-center justify-between gap-4 px-2"):
                # Left: Identity + Domains
                with ui.column().classes("gap-0.5"):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.label(top["name"]).classes("text-2xl sm:text-3xl font-bold text-white leading-tight")
                        if top["pronouns"]:
                            ui.label(f"({top['pronouns']})").classes("text-xs text-slate-400")
                        ui.button(icon="edit", on_click=_edit_identity, color=None).props(
                            "flat round dense size=sm"
                        ).classes("text-slate-400 hover:text-white").tooltip("Edit Character Identity")
                    ui.label(
                        f"{top['heritage_display']} • Lvl {top['level']} ({top['tier_label']}) {top['class_display']}"
                    ).classes("text-xs text-slate-300")
                    with ui.row().classes("items-center gap-1.5 flex-wrap mt-0.5"):
                        for dom in top["domains"]:
                            ui.label(dom["name"]).classes(
                                "text-[10px] font-bold uppercase tracking-wide px-1.5 py-0.5 rounded text-white"
                            ).style(f"background-color: {dom['color']};")
                        if top["spellcast_trait"]:
                            ui.label(f"Spellcast: {top['spellcast_trait']}").classes(
                                "text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-800 text-purple-200 border border-purple-700/60"
                            )

                # Center: Key Live Stat Chips
                with ui.row().classes("items-center gap-4 sm:gap-5 flex-wrap"):
                    ev_tip = top.get("evasion_tooltip") or ""
                    ev_col = ui.column().classes("items-center gap-0" + (" cursor-help" if ev_tip else ""))
                    if ev_tip:
                        ev_col.tooltip(ev_tip)
                    with ev_col:
                        ui.label("EVASION").classes("text-[10px] font-semibold text-slate-400")
                        ev_cls = "text-2xl font-bold " + (
                            "text-emerald-300 underline decoration-dotted decoration-emerald-400/70 underline-offset-4"
                            if top.get("evasion_equip_bonus", 0) > 0
                            else (
                                "text-amber-300 underline decoration-dotted decoration-amber-400/70 underline-offset-4"
                                if top.get("evasion_equip_bonus", 0) < 0
                                else (
                                    "text-white underline decoration-dotted decoration-slate-500 underline-offset-4"
                                    if ev_tip
                                    else "text-white"
                                )
                            )
                        )
                        ui.label(str(top["evasion"])).classes(ev_cls)

                    arm_tip = top.get("armor_score_tooltip") or ""
                    arm_col = ui.column().classes("items-center gap-0" + (" cursor-help" if arm_tip else ""))
                    if arm_tip:
                        arm_col.tooltip(arm_tip)
                    with arm_col:
                        ui.label("ARMOR").classes("text-[10px] font-semibold text-slate-400")
                        arm_cls = "text-2xl font-bold text-sky-300" + (
                            " underline decoration-dotted decoration-sky-400/70 underline-offset-4" if arm_tip else ""
                        )
                        ui.label(f"{top['armor_marked']}/{top['armor_score']}").classes(arm_cls)

                    with ui.column().classes("items-center gap-0"):
                        ui.label("HP MARKED").classes("text-[10px] font-semibold text-slate-400")
                        ui.label(f"{top['hp_marked']}/{top['hp_max']}").classes(f"text-2xl font-bold {hp_color}")
                        ui.label(f"{top['hp_remaining']} left").classes("text-[10px] text-slate-400 -mt-1")

                    with ui.column().classes("items-center gap-0"):
                        ui.label("STRESS").classes("text-[10px] font-semibold text-slate-400")
                        ui.label(f"{top['stress_marked']}/{top['stress_max']}").classes(f"text-2xl font-bold {stress_color}")
                        ui.label("Vulnerable!" if top["stress_full"] else f"{top['stress_remaining']} left").classes(
                            "text-[10px] text-rose-400 font-bold -mt-1" if top["stress_full"] else "text-[10px] text-slate-400 -mt-1"
                        )

                    with ui.column().classes("items-center gap-0"):
                        ui.label("HOPE").classes("text-[10px] font-semibold text-amber-300")
                        with ui.row().classes("items-center gap-1"):
                            ui.button(icon="remove", on_click=lambda: _adj_hope(-1), color=None).props(
                                "flat round dense size=xs"
                            ).classes("text-slate-300")
                            ui.label(f"{top['hope_current']}/{top['hope_max']}").classes("text-xl font-bold text-amber-300")
                            ui.button(icon="add", on_click=lambda: _adj_hope(1), color=None).props(
                                "flat round dense size=xs"
                            ).classes("text-slate-300")

                # Right: Downtime Rests & Rules Ref
                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                    ui.button(
                        f"Short Rest ({top['short_rests_since_long']}/3)",
                        icon="coffee",
                        on_click=lambda: _open_rest_dialog("short"),
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-slate-200 border-slate-600 px-2")
                    ui.button(
                        "Long Rest",
                        icon="hotel",
                        on_click=lambda: _open_rest_dialog("long"),
                        color=None,
                    ).props("unelevated dense no-caps size=sm").classes("bg-purple-700 hover:bg-purple-600 text-white px-2.5")
                    ui.button(
                        icon="menu_book",
                        on_click=_open_rules_ref,
                        color=None,
                    ).props("flat round dense").classes("text-slate-300 hover:text-white").tooltip("Daggerheart Rules Reference")

    _top_bar()
    return _top_bar
