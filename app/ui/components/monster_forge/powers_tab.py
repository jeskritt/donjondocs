"""
AI Helper Docstring
Purpose: Left-pane `Powers & Templates` tab for the 5e Monster Forge. Combines:
1. Custom Power Composer (freeform Traits, Actions, Bonus Actions, Reactions, Legendary & Lair Actions with 1-click dynamic CR formula chips).
2. Custom Save / AoE Special Action Builder (Breath Weapons, Gazes, Explosions with auto FoF AoE / 4×CR / Full DPR scaling).
3. Boss / Legendary Resistance / Legendary Actions / Lair Actions controls.
4. Active Features list (edit, reorder, remove) & removable Applied System Template chips.
5. 3-tab Ingredient Browser: Forge of Foes Powers (CC-BY), Bestiary Abilities mined from SRD 5.1/5.2 + Kobold Press + Level Up A5e (with auto name-reskin & Sync DC to CR toggle), and all 156 System Monster Templates.
Interactions:
- `app.services.monster_forge_data`: `FORGE_POWER_CATALOG`, `CUSTOM_FORMULA_CHIPS`, `CREATURE_TYPE_TEMPLATES`, `TACTICAL_ROLE_SPECS`.
- `app.services.monster_forge_engine`: `add_forge_power`, `add_default_legendary_kit`, `add_default_lair_kit`, `apply_system_template`, `remove_system_template`, `resolve_power_text`, `resolve_save_action_text`.
- `app.services.monster_forge_library`: `list_bestiary_abilities`, `adapt_bestiary_ability_for_monster`, `list_forge_templates`.
"""

from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from app.schemas.monster_forge import (
    FeatureSection,
    MonsterBlueprint,
    MonsterFeature,
    SaveActionSpec,
)
from app.services.combat_difficulty import MONSTER_ROLE_OPTIONS
from app.services.monster_forge_data import (
    ABILITY_KEYS,
    CONDITIONS,
    CREATURE_TYPE_TEMPLATES,
    CUSTOM_FORMULA_CHIPS,
    ELEMENTAL_DAMAGE_TYPES,
    FORGE_POWER_CATALOG,
    TACTICAL_ROLE_SPECS,
)
from app.services.monster_forge_engine import (
    add_default_lair_kit,
    add_default_legendary_kit,
    add_forge_power,
    apply_system_template,
    clear_lair_actions,
    clear_legendary_actions,
    detect_searched_element,
    evaluate_power_budget,
    matches_bestiary_ability_query,
    matches_fof_power_query,
    recalculate_blueprint,
    remove_system_template,
    resolve_power_text,
    resolve_save_action_text,
)
from app.services.monster_forge_library import (
    BESTIARY_SORT_OPTIONS,
    adapt_bestiary_ability_for_monster,
    filter_and_sort_bestiary_abilities,
    list_bestiary_abilities,
    list_forge_templates,
    reskin_monster_text,
)
from app.services.session import service_session
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext

_SECTION_LABELS: dict[FeatureSection, str] = {
    "trait": "Trait",
    "action": "Action",
    "bonus_action": "Bonus Action",
    "reaction": "Reaction",
    "legendary_action": "Legendary Action",
    "lair_action": "Lair Action",
}

_SECTION_BADGE_COLORS: dict[FeatureSection, str] = {
    "trait": "indigo-3",
    "action": "amber-3",
    "bonus_action": "green-4",
    "reaction": "cyan-3",
    "legendary_action": "purple-3",
    "lair_action": "red-4",
}

_RECHARGE_PRESETS = ["", "Recharge 5–6", "Recharge 4–6", "Recharge 6", "1/Day", "2/Day", "3/Day", "1/Encounter", "Costs 2 Actions", "Costs 3 Actions"]

_FOF_ROLE_THEMES: tuple[str, ...] = tuple(sorted({p.theme for p in FORGE_POWER_CATALOG if p.category == "Role"}))
_FOF_TYPE_THEMES: tuple[str, ...] = tuple(sorted({p.theme for p in FORGE_POWER_CATALOG if p.category == "Type"}))
_PAGE_SIZE = 40


def build_powers_tab(
    forge_state: dict[str, Any],
    user: UserContext,
    on_change: Callable[[], None],
) -> tuple[Callable[[], None], Callable[[], Any]]:
    """Mount the Powers, Bestiary Abilities & Templates tab; returns `(refresh_fn, ensure_loaded_fn)`."""
    lib_state: dict[str, Any] = {
        "browser_tab": "fof",
        "fof_filter": "recommended",
        "fof_role_theme": "__active__",
        "fof_type_theme": "__active__",
        "fof_search": "",
        "fof_element": "fire",
        "fof_power_elements": {},
        "bestiary_loaded": False,
        "bestiary_loading": False,
        "bestiary_rows": [],
        "bestiary_search": "",
        "bestiary_source": "__all__",
        "bestiary_section": "__all__",
        "bestiary_type": "__all__",
        "bestiary_sort": "popular",
        "bestiary_page": 1,
        "bestiary_sync_dc": True,
        "templates_loaded": False,
        "templates_loading": False,
        "templates_rows": [],
        "templates_search": "",
        "templates_page": 1,
    }

    async def _ensure_bestiary_loaded() -> None:
        if lib_state["bestiary_loaded"] or lib_state["bestiary_loading"]:
            return
        lib_state["bestiary_loading"] = True
        _bestiary_results.refresh()
        async with service_session() as session:
            lib_state["bestiary_rows"] = await list_bestiary_abilities(session, user)
        lib_state["bestiary_loaded"] = True
        lib_state["bestiary_loading"] = False
        _bestiary_results.refresh()

    async def _ensure_templates_loaded() -> None:
        if lib_state["templates_loaded"] or lib_state["templates_loading"]:
            return
        lib_state["templates_loading"] = True
        _templates_results.refresh()
        async with service_session() as session:
            lib_state["templates_rows"] = await list_forge_templates(session, user)
        lib_state["templates_loaded"] = True
        lib_state["templates_loading"] = False
        _templates_results.refresh()

    async def _ensure_all_loaded() -> None:
        await _ensure_templates_loaded()

    def _open_edit_feature_dialog(feat: MonsterFeature) -> None:
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-full max-w-xl").style(DIALOG_CARD_STYLE):
            ui.label(f"Edit {feat.name}").classes("text-base font-bold text-white mb-2")
            name_in = ui.input("Feature Name", value=feat.name).props("dense outlined dark").classes("w-full")
            with ui.row().classes("w-full gap-2 mt-1"):
                sec_in = ui.select(options=_SECTION_LABELS, value=feat.section, label="Section").props("dense outlined dark options-dense").classes("flex-1")
                rec_in = ui.select(
                    options=_RECHARGE_PRESETS, value=feat.recharge, label="Usage / Recharge",
                    new_value_mode="add-unique", with_input=True,
                ).props("dense outlined dark options-dense").classes("flex-1")
                el_in = ui.select(options=list(ELEMENTAL_DAMAGE_TYPES), value=feat.element or "fire", label="Element").props("dense outlined dark options-dense").classes("w-32")

            txt_in = ui.textarea("Description (supports CR tokens like {ac_dc}, {2cr}, {aoe_dmg})", value=feat.text_template).props(
                "dense outlined dark autogrow"
            ).classes("w-full mt-2")

            with ui.row().classes("w-full gap-1 flex-wrap mt-1"):
                for tok, lbl, tip in CUSTOM_FORMULA_CHIPS:
                    ui.button(
                        f"+ {lbl}",
                        on_click=lambda t=tok: txt_in.set_value((txt_in.value or "") + (" " if (txt_in.value or "") and not (txt_in.value or "").endswith(" ") else "") + t),
                        color=None,
                    ).props("outline dense no-caps size=xs").classes("text-indigo-300 border-indigo-400/40").tooltip(f"Insert {tok}: {tip}")

            def _save():
                bp_cur: MonsterBlueprint = forge_state["bp"]
                feat.name = (name_in.value or "").strip() or "Feature"
                feat.section = sec_in.value or "trait"
                feat.recharge = (rec_in.value or "").strip()
                feat.element = str(el_in.value or "fire")
                feat.text_template = (txt_in.value or "").strip()
                feat.save_action = None  # manual text override supersedes structured save spec
                if feat.section == "legendary_action":
                    bp_cur.is_legendary = True
                    if bp_cur.legendary_resistances == 0:
                        bp_cur.legendary_resistances = 3
                elif feat.section == "lair_action":
                    bp_cur.has_lair_actions = True
                on_change()
                _active_section.refresh()
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-400")
                ui.button("Update", on_click=_save).props("unelevated no-caps color=primary")
        dlg.open()

    # -----------------------------------------------------------------------
    # 1. Boss / Legendary / Lair & Active Features + Applied Templates
    # -----------------------------------------------------------------------
    @ui.refreshable
    def _active_section() -> None:
        bp: MonsterBlueprint = forge_state["bp"]

        # Boss / Legendary / Lair & Encounter Role (Minion / Horde / Elite) controls
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                with ui.row().classes("items-center gap-1.5"):
                    ui.label("Minion, Horde, Elite & Boss Scaling").classes("text-xs font-bold uppercase tracking-wider text-purple-300")
                    ui.icon("help_outline", size="14px").classes("text-slate-500 cursor-help").tooltip(
                        "Legendary tools shine at CR 5+ (vs Level 5+ parties): pair 1–3 Legendary Resistances with 3 Legendary Actions, "
                        "and keep Lair Actions tied to the environment rather than the creature's body."
                    )
                with ui.row().classes("items-center gap-3 flex-wrap"):
                    def _toggle_leg(e):
                        bp.is_legendary = bool(e.value)
                        if bp.is_legendary:
                            if bp.legendary_resistances == 0:
                                bp.legendary_resistances = 3
                            add_default_legendary_kit(bp)
                        else:
                            clear_legendary_actions(bp)
                        on_change()
                        _active_section.refresh()
                        _fof_results.refresh()

                    ui.switch("Legendary", value=bp.is_legendary, on_change=_toggle_leg).props("dense color=purple")

                    if bp.is_legendary:
                        ui.number(
                            "Resistances/Day", value=bp.legendary_resistances, min=0, max=5, step=1,
                            on_change=lambda e: (setattr(bp, "legendary_resistances", max(0, int(e.value or 0))), on_change()),
                        ).props("dense outlined dark").classes("w-32")
                        ui.number(
                            "Leg. Actions/Rnd", value=bp.legendary_actions_count, min=1, max=5, step=1,
                            on_change=lambda e: (setattr(bp, "legendary_actions_count", max(1, int(e.value or 3))), on_change()),
                        ).props("dense outlined dark").classes("w-32")

                    def _toggle_lair(e):
                        bp.has_lair_actions = bool(e.value)
                        if bp.has_lair_actions:
                            add_default_lair_kit(bp)
                        else:
                            clear_lair_actions(bp)
                        on_change()
                        _active_section.refresh()
                        _fof_results.refresh()

                    ui.switch("Lair Actions", value=bp.has_lair_actions, on_change=_toggle_lair).props("dense color=red-4")

            # 1-click Minion / Horde / Elite role pills that rescale AC & HP immediately
            with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                ui.label("Role:").classes("text-[11px] font-semibold text-slate-400 mr-1")
                for r_key, r_short, r_tip in (
                    ("standard", "Standard", "Normal CR monster AC & HP"),
                    ("minion_1hp", "1-HP Minion (4:1)", "1 HP + Evasion on successful saves (4:1 ratio)"),
                    ("minion_um5", "UM5 Minion (3:1)", "AC −1, ¼ HP (Ultramodern5 3:1 ratio)"),
                    ("minion_um5_drone", "UM5 Drone (4:1)", "AC −1, ¼ HP (Ultramodern5 Drone 4:1 ratio)"),
                    ("minion_mcdm", "MCDM Minion", "7 + CR HP (Flee, Mortals! 5/8/10:1 ratio)"),
                    ("horde", "A5e Horde", "8 + CR + CON HP (Monstrous Menagerie II Horde)"),
                    ("elite", "A5e Elite", "2× HP Elite boss"),
                ):
                    active_r = bp.monster_role == r_key

                    def _set_mrole(rk: str = r_key):
                        bp.monster_role = rk  # type: ignore[assignment]
                        recalculate_blueprint(bp)
                        notify_success(f"Encounter Role set to {MONSTER_ROLE_OPTIONS.get(rk, rk)}")  # type: ignore[arg-type]
                        on_change()
                        forge_state["refresh_all"]()

                    ui.button(r_short, on_click=_set_mrole, color=None).props(
                        ("unelevated" if active_r else "outline") + " dense no-caps size=xs"
                    ).classes(
                        "bg-amber-600 text-white font-semibold px-2"
                        if active_r
                        else "text-slate-300 border-slate-700 hover:border-amber-400/60 px-2"
                    ).tooltip(r_tip)

        # Applied System Templates chips
        if bp.applied_templates:
            with ui.card().classes("w-full p-2.5 bg-[#181826] border border-amber-500/40"):
                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                    ui.label("Applied Templates:").classes("text-xs font-bold text-amber-300")
                    for tpl in bp.applied_templates:
                        def _rm_tpl(tid: str = tpl.template_id):
                            remove_system_template(bp, tid)
                            on_change()
                            forge_state["refresh_all"]()

                        ui.button(
                            f"{tpl.name} ×",
                            on_click=_rm_tpl,
                            color=None,
                        ).props("unelevated dense no-caps size=xs").classes("bg-amber-800/80 text-amber-100 px-2").tooltip(
                            f"Click to remove {tpl.name} template ({tpl.source_system})"
                        )

        # Active Features List
        p_budget = evaluate_power_budget(bp)
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    ui.label(f"Active Traits & Powers ({p_budget['header_summary']})").classes("text-xs font-bold uppercase tracking-wider text-indigo-300")
                    ui.badge(p_budget["badge"], color=p_budget["color"]).props("outline").classes("text-[10px] cursor-help").tooltip(
                        p_budget["tooltip"]
                    )
                type_hint = CREATURE_TYPE_TEMPLATES.get(bp.creature_type, {}).get("guidance", "")
                if type_hint:
                    ui.icon("help_outline", size="14px").classes("text-slate-500 cursor-help").tooltip(
                        f"{bp.creature_type} tip: {type_hint}"
                    )
            if not bp.features:
                ui.label("No powers added yet. Author a custom power below, or pull from Forge of Foes, Bestiary Abilities, or System Templates.").classes(
                    "text-xs text-slate-400 italic"
                )
            else:
                with ui.column().classes("w-full gap-1.5"):
                    for idx, feat in enumerate(bp.features):
                        resolved = (
                            resolve_save_action_text(feat.save_action, bp)
                            if feat.save_action
                            else resolve_power_text(feat.text_template, bp, element=feat.element)
                        )
                        with ui.row().classes("w-full items-start justify-between p-2 rounded bg-[#141422] border border-slate-800 gap-2"):
                            with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                    ui.badge(_SECTION_LABELS.get(feat.section, feat.section), color=_SECTION_BADGE_COLORS.get(feat.section, "indigo-3")).props("outline")
                                    ui.label(feat.name + (f" ({feat.recharge})" if feat.recharge else "")).classes("text-xs font-bold text-white")
                                    if feat.source_label:
                                        ui.label(feat.source_label).classes("text-[10px] text-slate-500")
                                ui.label(resolved).classes("text-xs text-slate-300 leading-snug")
                            with ui.row().classes("gap-0.5 no-wrap"):
                                if idx > 0:
                                    def _up(i: int = idx):
                                        bp.features[i - 1], bp.features[i] = bp.features[i], bp.features[i - 1]
                                        on_change()
                                        _active_section.refresh()
                                    ui.button(icon="arrow_upward", on_click=_up, color=None).props("flat round dense size=xs").classes("text-slate-400")
                                if idx < len(bp.features) - 1:
                                    def _dn(i: int = idx):
                                        bp.features[i + 1], bp.features[i] = bp.features[i], bp.features[i + 1]
                                        on_change()
                                        _active_section.refresh()
                                    ui.button(icon="arrow_downward", on_click=_dn, color=None).props("flat round dense size=xs").classes("text-slate-400")
                                ui.button(icon="edit", on_click=lambda f=feat: _open_edit_feature_dialog(f), color=None).props("flat round dense size=xs").classes("text-indigo-300").tooltip("Edit power")

                                def _del(i: int = idx):
                                    bp.features.pop(i)
                                    on_change()
                                    _active_section.refresh()
                                    _fof_results.refresh()
                                ui.button(icon="delete", on_click=_del, color=None).props("flat round dense size=xs").classes("text-rose-400").tooltip("Remove")

    _active_section()

    # -----------------------------------------------------------------------
    # 2. Custom Power Composer & Custom Save/AoE Builder (always accessible)
    # -----------------------------------------------------------------------
    with ui.expansion("Author Custom Power or AoE / Save Action", icon="edit_note", value=False).classes(
        "w-full bg-[#161624] border border-indigo-500/40 rounded-lg mt-2"
    ).props("dense header-class='text-indigo-300 text-xs font-bold uppercase tracking-wider'"):
        with ui.column().classes("w-full gap-2 p-2"):
            with ui.row().classes("w-full gap-2 flex-wrap"):
                c_name = ui.input("Custom Power Name*", placeholder="e.g. Shadow Step, Venomous Spit, Soul Rend").props("dense outlined dark").classes("flex-1 min-w-[180px]")
                c_sec = ui.select(options=_SECTION_LABELS, value="trait", label="Section").props("dense outlined dark options-dense").classes("w-36")
                c_rec = ui.select(
                    options=_RECHARGE_PRESETS, value="", label="Usage / Recharge",
                    new_value_mode="add-unique", with_input=True,
                ).props("dense outlined dark options-dense").classes("w-36")

            c_txt = ui.textarea(
                "Description (Markdown — static text OR click chips below for live CR-scaling tokens)",
                placeholder="Write any custom trait, action, reaction, or boss power…",
            ).props("dense outlined dark autogrow").classes("w-full")

            with ui.row().classes("w-full items-center gap-1 flex-wrap"):
                ui.label("CR Tokens:").classes("text-[11px] text-slate-400 mr-1")
                for tok, lbl, tip in CUSTOM_FORMULA_CHIPS:
                    ui.button(
                        f"+ {lbl}",
                        on_click=lambda t=tok: c_txt.set_value((c_txt.value or "") + (" " if (c_txt.value or "") and not (c_txt.value or "").endswith(" ") else "") + t),
                        color=None,
                    ).props("outline dense no-caps size=xs").classes("text-indigo-300 border-indigo-400/40").tooltip(f"Insert {tok}: {tip}")

            def _add_custom_power():
                nm = (c_name.value or "").strip()
                desc = (c_txt.value or "").strip()
                if not nm or not desc:
                    notify_error("Enter both a power name and description.")
                    return
                bp: MonsterBlueprint = forge_state["bp"]
                sec: FeatureSection = c_sec.value or "trait"
                if sec == "legendary_action":
                    bp.is_legendary = True
                if sec == "lair_action":
                    bp.has_lair_actions = True
                bp.features.append(
                    MonsterFeature(
                        section=sec,
                        name=nm,
                        recharge=(c_rec.value or "").strip(),
                        text_template=desc,
                        source_label="Custom",
                        is_custom=True,
                    )
                )
                c_name.set_value("")
                c_txt.set_value("")
                c_rec.set_value("")
                notify_success(f"Added custom {_SECTION_LABELS[sec]}: {nm}")
                on_change()
                _active_section.refresh()

            ui.button("Add Custom Power", icon="add_circle", on_click=_add_custom_power).props("unelevated dense no-caps color=primary").classes("self-end")

            ui.separator().classes("my-1 bg-slate-800")
            ui.label("Quick AoE / Save Special Action Builder (Breath Weapon, Gaze, Explosion)").classes("text-xs font-bold text-amber-300")
            with ui.row().classes("w-full gap-2 flex-wrap"):
                s_name = ui.input("Action Name", value="Elemental Breath").props("dense outlined dark").classes("flex-1 min-w-[150px]")
                s_rec = ui.select(options=_RECHARGE_PRESETS, value="Recharge 5–6", label="Recharge", new_value_mode="add-unique", with_input=True).props("dense outlined dark options-dense").classes("w-36")
                s_shape = ui.select(options={"cone": "Cone", "line": "Line", "sphere": "Sphere", "cube": "Cube", "emanation": "Emanation", "single": "Single Target"}, value="cone", label="Area").props("dense outlined dark options-dense").classes("w-32")
                s_size = ui.number("Size (ft)", value=30, min=5, max=120, step=5).props("dense outlined dark").classes("w-24")
            with ui.row().classes("w-full gap-2 flex-wrap items-center"):
                s_save = ui.select(options={k: k.upper() for k in ABILITY_KEYS}, value="dex", label="Save").props("dense outlined dark options-dense").classes("w-24")
                s_el = ui.select(options=list(ELEMENTAL_DAMAGE_TYPES), value="fire", label="Damage Type").props("dense outlined dark options-dense").classes("w-32")
                s_scale = ui.select(
                    options={"aoe_half_dpr": "FoF AoE (½ DPR)", "4x_cr": "Dragon Breath (4×CR)", "single_full_dpr": "Single (Full DPR)"},
                    value="aoe_half_dpr",
                    label="CR Damage Scale",
                ).props("dense outlined dark options-dense").classes("w-44")
                s_cond = ui.select(options=[""] + list(CONDITIONS), value="", label="Rider Condition").props("dense outlined dark options-dense").classes("w-36")
                s_half = ui.checkbox("Half on save", value=True).props("dense dark").classes("text-xs")

            def _add_save_action():
                bp: MonsterBlueprint = forge_state["bp"]
                nm = (s_name.value or "").strip() or "Special Blast"
                spec = SaveActionSpec(
                    save_ability=s_save.value or "dex",
                    area_shape=s_shape.value or "cone",
                    area_size_ft=max(5, int(s_size.value or 30)),
                    damage_type=str(s_el.value or "fire"),
                    damage_scaling=s_scale.value or "aoe_half_dpr",
                    half_on_success=bool(s_half.value),
                    rider_condition=str(s_cond.value or ""),
                )
                bp.features.append(
                    MonsterFeature(
                        section="action",
                        name=nm,
                        recharge=(s_rec.value or "").strip(),
                        text_template=resolve_save_action_text(spec, bp),
                        source_label="Custom AoE",
                        is_custom=True,
                        save_action=spec,
                    )
                )
                notify_success(f"Added CR-scaling AoE action: {nm}")
                on_change()
                _active_section.refresh()

            ui.button("Add CR-Scaling Save Action", icon="local_fire_department", on_click=_add_save_action, color=None).props(
                "unelevated dense no-caps"
            ).classes("bg-amber-700 text-white self-end px-3")

    # -----------------------------------------------------------------------
    # 3. 3-Tab Ingredient Browser: FoF Powers | Bestiary Abilities | Templates
    # -----------------------------------------------------------------------
    with ui.card().classes("w-full p-3 bg-[#141422] border border-slate-800 mt-3"):
        async def _on_btab_change(e):
            val = str(e.value or "fof")
            lib_state["browser_tab"] = val
            if val == "fof":
                _fof_results.refresh()
            elif val == "bestiary":
                if lib_state["bestiary_loaded"]:
                    _bestiary_results.refresh()
                else:
                    await _ensure_bestiary_loaded()
            elif val == "templates":
                if lib_state["templates_loaded"]:
                    _templates_results.refresh()
                else:
                    await _ensure_templates_loaded()

        with ui.tabs(value="fof", on_change=_on_btab_change).classes("w-full border-b border-slate-800 mb-2").props("dense no-caps align=left inline-label") as btabs:
            ui.tab("fof", label="Forge of Foes Powers", icon="bolt")
            ui.tab("bestiary", label="Bestiary Abilities (SRD · KP · A5e)", icon="menu_book")
            ui.tab("templates", label="System Templates (156)", icon="layers")

        with ui.tab_panels(btabs, value="fof").classes("w-full bg-transparent p-0"):
            # --- Subtab A: Forge of Foes Powers (CC-BY) ---
            with ui.tab_panel("fof").classes("p-0"):
                with ui.row().classes("w-full items-center gap-2 flex-wrap mb-2"):
                    def _on_fof_filter_change(e) -> None:
                        new_flt = str(e.value or "all")
                        lib_state["fof_filter"] = new_flt
                        if new_flt == "Role":
                            lib_state["fof_role_theme"] = "__active__"
                        elif new_flt == "Type":
                            lib_state["fof_type_theme"] = "__active__"
                        _fof_results.refresh()

                    ui.select(
                        options={
                            "recommended": "Recommended for Role & Type",
                            "all": "All FoF Powers",
                            "Common": "Common Powers",
                            "Role": "Role Powers",
                            "Type": "Creature Type Powers",
                            "Legendary": "Legendary Actions",
                            "Lair": "Lair Actions",
                        },
                        value=lib_state["fof_filter"],
                        label="Filter",
                        on_change=_on_fof_filter_change,
                    ).props("dense outlined dark options-dense").classes("w-52")

                    ui.input(
                        placeholder="Search powers…",
                        on_change=lambda e: (lib_state.__setitem__("fof_search", str(e.value or "")), _fof_results.refresh()),
                    ).props("dense outlined dark clearable debounce=200").classes("flex-1 min-w-[150px]")

                @ui.refreshable
                def _fof_results() -> None:
                    bp: MonsterBlueprint = forge_state["bp"]
                    q = (lib_state["fof_search"] or "").strip().lower()
                    flt = lib_state["fof_filter"]
                    role_spec = TACTICAL_ROLE_SPECS[bp.tactical_role]
                    role_rec_ids = set(role_spec.recommended_power_ids)
                    type_rec_ids = set((CREATURE_TYPE_TEMPLATES.get(bp.creature_type) or {}).get("recommended_powers") or ())
                    rec_ids = role_rec_ids | type_rec_ids
                    existing_pids = {f.power_id for f in bp.features if f.power_id}
                    rec_powers = [p for p in FORGE_POWER_CATALOG if p.id in rec_ids]

                    # Resolve effective Role / Type sub-filter (defaults to active monster's Role / Type)
                    active_role_theme = role_spec.label if role_spec.label in _FOF_ROLE_THEMES else "__all__"
                    sel_role_theme = (
                        active_role_theme
                        if lib_state["fof_role_theme"] == "__active__"
                        else lib_state["fof_role_theme"]
                    )
                    active_type_theme = bp.creature_type if bp.creature_type in _FOF_TYPE_THEMES else "__all__"
                    sel_type_theme = (
                        active_type_theme
                        if lib_state["fof_type_theme"] == "__active__"
                        else lib_state["fof_type_theme"]
                    )

                    searched_el = detect_searched_element(q)
                    widened_search = bool(q) and flt == "recommended"

                    items = []
                    for p in FORGE_POWER_CATALOG:
                        if flt == "recommended" and not widened_search and rec_ids and p.id not in rec_ids:
                            continue
                        elif flt not in ("recommended", "all") and p.category != flt:
                            continue
                        if flt == "Role" and sel_role_theme != "__all__" and p.theme != sel_role_theme:
                            continue
                        if flt == "Type" and sel_type_theme != "__all__" and p.theme != sel_type_theme:
                            continue
                        p_cur_el = str(
                            lib_state["fof_power_elements"].get(p.id)
                            or ("poison" if p.id == "poisonous_demise" else lib_state["fof_element"])
                        )
                        if q and not matches_fof_power_query(p, q, p_cur_el):
                            continue
                        items.append(p)
                    if not items and flt == "recommended" and not q:
                        items = list(FORGE_POWER_CATALOG)[:20]

                    # Contextual Role/Type sub-filter + summary + 1-click + Add Suggested
                    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap mb-2"):
                        with ui.row().classes("items-center gap-2 flex-wrap"):
                            if flt == "Role":
                                role_opts = {"__all__": "All Roles"}
                                for rt in _FOF_ROLE_THEMES:
                                    role_opts[rt] = f"{rt} (Active)" if rt == role_spec.label else rt
                                ui.select(
                                    options=role_opts,
                                    value=sel_role_theme if sel_role_theme in role_opts else "__all__",
                                    label="Role",
                                    on_change=lambda e: (
                                        lib_state.__setitem__("fof_role_theme", str(e.value or "__all__")),
                                        _fof_results.refresh(),
                                    ),
                                ).props("dense outlined dark options-dense").classes("w-44")
                            elif flt == "Type":
                                type_opts = {"__all__": "All Types"}
                                for tt in _FOF_TYPE_THEMES:
                                    type_opts[tt] = f"{tt} (Active)" if tt == bp.creature_type else tt
                                ui.select(
                                    options=type_opts,
                                    value=sel_type_theme if sel_type_theme in type_opts else "__all__",
                                    label="Creature Type",
                                    on_change=lambda e: (
                                        lib_state.__setitem__("fof_type_theme", str(e.value or "__all__")),
                                        _fof_results.refresh(),
                                    ),
                                ).props("dense outlined dark options-dense").classes("w-48")

                            if widened_search:
                                summary_lbl = f"Search across all Forge of Foes powers ({len(items)})"
                            elif flt == "recommended":
                                summary_lbl = f"Recommended for {role_spec.label} · {bp.creature_type} ({len(items)})"
                            elif flt == "Role":
                                lbl_r = "All Roles" if sel_role_theme == "__all__" else f"{sel_role_theme} Role"
                                summary_lbl = f"{lbl_r} Powers ({len(items)})"
                            elif flt == "Type":
                                lbl_t = "All Types" if sel_type_theme == "__all__" else f"{sel_type_theme} Type"
                                summary_lbl = f"{lbl_t} Powers ({len(items)})"
                            else:
                                summary_lbl = f"Showing {len(items)} powers"
                            ui.label(summary_lbl).classes("text-[11px] text-slate-400 font-medium")

                        next_suggested = next((p for p in rec_powers if p.id not in existing_pids), None)
                        if next_suggested is not None:
                            def _add_suggested(pid: str = next_suggested.id, pname: str = next_suggested.name, sec: FeatureSection = next_suggested.section) -> None:
                                if sec == "legendary_action":
                                    bp.is_legendary = True
                                if sec == "lair_action":
                                    bp.has_lair_actions = True
                                add_forge_power(bp, pid, element=lib_state["fof_element"])
                                notify_success(f"Added suggested power: {pname}")
                                on_change()
                                _active_section.refresh()
                                _fof_results.refresh()

                            ui.button(
                                f"+ Add Suggested ({next_suggested.name})",
                                icon="bolt",
                                on_click=_add_suggested,
                                color=None,
                            ).props("outline dense no-caps size=xs").classes("text-indigo-300 border-indigo-400/50 px-2").tooltip(
                                f"Add the next recommended {role_spec.label} / {bp.creature_type} power in one click"
                            )

                    with ui.column().classes("w-full gap-1.5 max-h-72 overflow-y-auto pr-1"):
                        for p in items:
                            uses_el = "{element}" in p.text_template
                            default_el = searched_el or ("poison" if p.id == "poisonous_demise" else lib_state["fof_element"])
                            p_el = str(lib_state["fof_power_elements"].get(p.id) or default_el)
                            preview = resolve_power_text(p.text_template, bp, element=p_el)
                            already_added = p.id in existing_pids

                            def _add_p(pid: str = p.id, sec: FeatureSection = p.section, pname: str = p.name, elem: str = p_el):
                                if sec == "legendary_action":
                                    bp.is_legendary = True
                                if sec == "lair_action":
                                    bp.has_lair_actions = True
                                add_forge_power(bp, pid, element=elem)
                                notify_success(f"Added {pname}")
                                on_change()
                                _active_section.refresh()
                                _fof_results.refresh()

                            with ui.row().classes("w-full items-start justify-between p-2 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                                with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                    with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                        ui.badge(_SECTION_LABELS[p.section], color=_SECTION_BADGE_COLORS[p.section]).props("outline")
                                        ui.label(p.name + (f" ({p.recharge})" if p.recharge else "")).classes("text-xs font-semibold text-white")
                                        if p.id in role_rec_ids:
                                            ui.badge(role_spec.label, color="amber-4").props("outline").classes("text-[10px]")
                                        if p.id in type_rec_ids:
                                            ui.badge(bp.creature_type, color="green-4").props("outline").classes("text-[10px]")
                                        ui.label(p.theme).classes("text-[10px] text-slate-500")
                                    ui.label(preview).classes("text-[11px] text-slate-300 leading-snug")
                                with ui.row().classes("items-center gap-1.5 shrink-0 no-wrap"):
                                    if uses_el:
                                        ui.select(
                                            options=list(ELEMENTAL_DAMAGE_TYPES),
                                            value=p_el,
                                            label="Element",
                                            on_change=lambda e, pid=p.id: (
                                                lib_state["fof_power_elements"].__setitem__(pid, str(e.value or "fire")),
                                                _fof_results.refresh(),
                                            ),
                                        ).props("dense outlined dark options-dense").classes("w-24").tooltip(
                                            f"Damage element for {p.name}"
                                        )
                                    ui.button(
                                        "✓ Added" if already_added else "+ Add",
                                        on_click=_add_p,
                                        color=None,
                                    ).props(("outline" if already_added else "unelevated") + " dense no-caps size=xs").classes(
                                        "text-emerald-300 border-emerald-500/50 px-2.5 shrink-0"
                                        if already_added
                                        else "bg-indigo-600 text-white px-2.5 shrink-0"
                                    )

                _fof_results()

            # --- Subtab B: Bestiary Abilities Extractor (SRD · Kobold Press · A5e) ---
            with ui.tab_panel("bestiary").classes("p-0"):
                def _set_bestiary_filter(key: str, val: Any) -> None:
                    lib_state[key] = val
                    lib_state["bestiary_page"] = 1
                    _bestiary_results.refresh()

                with ui.row().classes("w-full items-center gap-2 flex-wrap mb-2"):
                    ui.input(
                        placeholder="Search Pack Tactics, Magic Resistance, Breath, Aura, Gaze…",
                        on_change=lambda e: _set_bestiary_filter("bestiary_search", str(e.value or "")),
                    ).props("dense outlined dark clearable debounce=250").classes("flex-1 min-w-[200px]")

                    ui.select(
                        options={
                            "__all__": "All Sources",
                            "SRD 5e": "SRD 5.1 / 5.2",
                            "Kobold Press": "Kobold Press (ToB / CC)",
                            "Level Up: A5e": "Level Up: A5e",
                            "Sci-Fi / Modern 5e": "UM5 / Voidrunner",
                        },
                        value=lib_state["bestiary_source"],
                        label="Source",
                        on_change=lambda e: _set_bestiary_filter("bestiary_source", str(e.value or "__all__")),
                    ).props("dense outlined dark options-dense").classes("w-44")

                    ui.select(
                        options={"__all__": "All Sections", **_SECTION_LABELS},
                        value=lib_state["bestiary_section"],
                        label="Section",
                        on_change=lambda e: _set_bestiary_filter("bestiary_section", str(e.value or "__all__")),
                    ).props("dense outlined dark options-dense").classes("w-36")

                    ui.select(
                        options=BESTIARY_SORT_OPTIONS,
                        value=lib_state["bestiary_sort"],
                        label="Sort",
                        on_change=lambda e: _set_bestiary_filter("bestiary_sort", str(e.value or "popular")),
                    ).props("dense outlined dark options-dense").classes("w-44")

                    ui.checkbox(
                        "Sync DC to CR",
                        value=lib_state["bestiary_sync_dc"],
                        on_change=lambda e: lib_state.__setitem__("bestiary_sync_dc", bool(e.value)),
                    ).props("dense dark").classes("text-xs").tooltip(
                        "Convert hardcoded DC numbers in pulled abilities into live {ac_dc} so they scale with your CR"
                    )

                @ui.refreshable
                def _bestiary_results() -> None:
                    if lib_state["bestiary_loading"]:
                        with ui.row().classes("items-center gap-2 py-4"):
                            ui.spinner("dots", size="sm", color="indigo")
                            ui.label("Indexing license-clean abilities from SRD, Kobold Press & A5e bestiaries…").classes("text-xs text-slate-400")
                        return
                    rows = lib_state["bestiary_rows"]
                    if not rows:
                        ui.label("Click to load Bestiary Abilities.").classes("text-xs text-slate-400 italic")
                        return

                    bp_cur: MonsterBlueprint = forge_state["bp"]
                    active_ct = bp_cur.creature_type or ""
                    type_opts: dict[str, str] = {
                        "__all__": "All Creature Types",
                        "__active_and_general__": f"{active_ct} + General" if active_ct else "Active Type + General",
                        "__general__": "General",
                    }
                    for ct in CREATURE_TYPE_TEMPLATES:
                        type_opts[ct] = f"{ct} (Active)" if ct == active_ct else ct

                    filtered = filter_and_sort_bestiary_abilities(
                        rows,
                        query=lib_state["bestiary_search"],
                        source=lib_state["bestiary_source"],
                        section=lib_state["bestiary_section"],
                        creature_type_filter=lib_state["bestiary_type"],
                        active_creature_type=active_ct,
                        sort_by=lib_state["bestiary_sort"],
                        query_matcher=matches_bestiary_ability_query,
                    )

                    total = len(filtered)
                    total_pages = max(1, (total + _PAGE_SIZE - 1) // _PAGE_SIZE)
                    cur_page = max(1, min(int(lib_state["bestiary_page"] or 1), total_pages))
                    lib_state["bestiary_page"] = cur_page
                    start = (cur_page - 1) * _PAGE_SIZE
                    end = min(total, start + _PAGE_SIZE)
                    page_items = filtered[start:end]

                    def _go_bpage(p_num: int) -> None:
                        lib_state["bestiary_page"] = max(1, min(p_num, total_pages))
                        _bestiary_results.refresh()

                    def _render_bestiary_pager() -> None:
                        if total_pages <= 1:
                            return
                        with ui.row().classes("items-center gap-1"):
                            prev_b = ui.button(
                                icon="chevron_left",
                                on_click=lambda: _go_bpage(cur_page - 1),
                                color=None,
                            ).props("flat round dense size=xs aria-label='Previous abilities page'").classes("text-slate-300")
                            if cur_page <= 1:
                                prev_b.disable()
                            ui.label(f"Page {cur_page} / {total_pages}").classes("text-[11px] text-slate-300 font-mono px-1")
                            next_b = ui.button(
                                icon="chevron_right",
                                on_click=lambda: _go_bpage(cur_page + 1),
                                color=None,
                            ).props("flat round dense size=xs aria-label='Next abilities page'").classes("text-slate-300")
                            if cur_page >= total_pages:
                                next_b.disable()

                    range_txt = f"Showing {start + 1}–{end} of {total:,} deduplicated abilities" if total else "0 matching abilities"
                    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap mb-1.5"):
                        ui.select(
                            options=type_opts,
                            value=lib_state["bestiary_type"] if lib_state["bestiary_type"] in type_opts else "__all__",
                            label="Creature Type",
                            on_change=lambda e: _set_bestiary_filter("bestiary_type", str(e.value or "__all__")),
                        ).props("dense outlined dark options-dense").classes("w-52").tooltip(
                            "Abilities appearing on 3+ creature types are tagged General; pick a specific type for signature abilities"
                        )
                        with ui.row().classes("items-center gap-2"):
                            ui.label(range_txt).classes("text-[11px] text-slate-400")
                            _render_bestiary_pager()
                    with ui.column().classes("w-full gap-1.5 max-h-72 overflow-y-auto pr-1"):
                        for ab in page_items:
                            def _pull_ab(ability=ab):
                                bp: MonsterBlueprint = forge_state["bp"]
                                feat = adapt_bestiary_ability_for_monster(
                                    ability,
                                    bp.name,
                                    sync_dc_to_cr=bool(lib_state["bestiary_sync_dc"]),
                                )
                                if feat.section == "legendary_action":
                                    bp.is_legendary = True
                                if feat.section == "lair_action":
                                    bp.has_lair_actions = True
                                bp.features.append(feat)
                                notify_success(f"Pulled {feat.name} from {ability.source_monster}")
                                on_change()
                                _active_section.refresh()

                            with ui.row().classes("w-full items-start justify-between p-2 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                                with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                    with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                        ui.badge(_SECTION_LABELS.get(ab.section, ab.section), color=_SECTION_BADGE_COLORS.get(ab.section, "indigo-3")).props("outline")
                                        ui.label(ab.name + (f" ({ab.recharge})" if ab.recharge else "")).classes("text-xs font-semibold text-white")
                                        if ab.is_general:
                                            gen_tip = (
                                                f"General ability — appears across {len(ab.creature_types)} creature types: {', '.join(ab.creature_types)}"
                                                if ab.creature_types
                                                else "General ability"
                                            )
                                            ui.badge("General", color="cyan-3").props("outline").classes("text-[10px] cursor-help").tooltip(gen_tip)
                                        else:
                                            for ct_tag in ab.creature_types:
                                                t_col = "green-4" if ct_tag == active_ct else "indigo-3"
                                                ui.badge(ct_tag, color=t_col).props("outline").classes("text-[10px]")
                                        ui.badge(ab.source_group, color="teal-3").props("outline")
                                        cr_bit = f" · CR {ab.source_cr}" if ab.source_cr else ""
                                        cnt_txt = f" · {ab.monster_count} monsters" if ab.monster_count > 1 else ""
                                        ui.label(f"{ab.source_monster}{cr_bit} ({ab.source_book}){cnt_txt}").classes("text-[10px] text-slate-400")
                                    bp_preview: MonsterBlueprint = forge_state["bp"]
                                    prev_desc = reskin_monster_text(ab.description, ab.source_monster, bp_preview.name)
                                    ui.label(prev_desc[:260] + ("…" if len(prev_desc) > 260 else "")).classes("text-[11px] text-slate-300 leading-snug")
                                ui.button("+ Pull", on_click=_pull_ab, color=None).props("unelevated dense no-caps size=xs").classes("bg-emerald-700 text-white px-2.5 shrink-0")

                    if total_pages > 1:
                        with ui.row().classes("w-full items-center justify-between mt-1.5 pt-1 border-t border-slate-800/80"):
                            ui.label(range_txt).classes("text-[11px] text-slate-500")
                            _render_bestiary_pager()

                _bestiary_results()

            # --- Subtab C: System Monster Templates (156) ---
            with ui.tab_panel("templates").classes("p-0"):
                ui.input(
                    placeholder="Search Vampire, Lich, Half-Dragon, Skeleton, Clockwork, Cybernetic…",
                    on_change=lambda e: (
                        lib_state.__setitem__("templates_search", str(e.value or "")),
                        lib_state.__setitem__("templates_page", 1),
                        _templates_results.refresh(),
                    ),
                ).props("dense outlined dark clearable debounce=200").classes("w-full mb-2")

                @ui.refreshable
                def _templates_results() -> None:
                    if lib_state["templates_loading"]:
                        ui.spinner("dots", size="sm", color="amber")
                        return
                    rows = lib_state["templates_rows"]
                    q = (lib_state["templates_search"] or "").strip().lower()
                    filtered = [
                        t for t in rows
                        if not q or q in str(t.get("name", "")).lower() or q in str(t.get("summary", "")).lower() or q in str(t.get("source_system", "")).lower()
                    ]
                    bp: MonsterBlueprint = forge_state["bp"]
                    applied_ids = {t.template_id for t in bp.applied_templates}
                    t_total = len(filtered)
                    t_pages = max(1, (t_total + _PAGE_SIZE - 1) // _PAGE_SIZE)
                    t_cur = max(1, min(int(lib_state["templates_page"] or 1), t_pages))
                    lib_state["templates_page"] = t_cur
                    t_start = (t_cur - 1) * _PAGE_SIZE
                    t_end = min(t_total, t_start + _PAGE_SIZE)

                    def _go_tpage(p_num: int) -> None:
                        lib_state["templates_page"] = max(1, min(p_num, t_pages))
                        _templates_results.refresh()

                    t_range_txt = f"Showing {t_start + 1}–{t_end} of {t_total} system templates" if t_total else "0 matching templates"
                    with ui.row().classes("w-full items-center justify-between mb-1"):
                        ui.label(t_range_txt).classes("text-[11px] text-slate-400")
                        if t_pages > 1:
                            with ui.row().classes("items-center gap-1"):
                                tp_prev = ui.button(icon="chevron_left", on_click=lambda: _go_tpage(t_cur - 1), color=None).props(
                                    "flat round dense size=xs aria-label='Previous templates page'"
                                ).classes("text-slate-300")
                                if t_cur <= 1:
                                    tp_prev.disable()
                                ui.label(f"Page {t_cur} / {t_pages}").classes("text-[11px] text-slate-300 font-mono px-1")
                                tp_next = ui.button(icon="chevron_right", on_click=lambda: _go_tpage(t_cur + 1), color=None).props(
                                    "flat round dense size=xs aria-label='Next templates page'"
                                ).classes("text-slate-300")
                                if t_cur >= t_pages:
                                    tp_next.disable()
                    with ui.column().classes("w-full gap-1.5 max-h-72 overflow-y-auto pr-1"):
                        for tpl in filtered[t_start:t_end]:
                            tid = str(tpl.get("id") or "")
                            is_applied = tid in applied_ids

                            def _toggle_tpl(t_dict=tpl, already=is_applied):
                                if already:
                                    remove_system_template(forge_state["bp"], str(t_dict.get("id") or ""))
                                    notify_success(f"Removed {t_dict.get('name')} template")
                                else:
                                    apply_system_template(forge_state["bp"], t_dict)
                                    notify_success(f"Applied {t_dict.get('name')} template")
                                on_change()
                                forge_state["refresh_all"]()
                                _templates_results.refresh()

                            with ui.row().classes("w-full items-start justify-between p-2 rounded bg-[#1d1d2e] hover:bg-[#25253a] gap-2"):
                                with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                    with ui.row().classes("items-center gap-1.5 flex-wrap"):
                                        ui.label(str(tpl.get("name") or "")).classes("text-xs font-semibold text-white")
                                        ui.badge(str(tpl.get("source_system") or "5e"), color="amber-3").props("outline")
                                    if tpl.get("summary"):
                                        ui.label(str(tpl.get("summary"))[:220]).classes("text-[11px] text-slate-300 leading-snug")
                                ui.button(
                                    "Remove" if is_applied else "+ Apply",
                                    on_click=_toggle_tpl,
                                    color=None,
                                ).props(("outline" if is_applied else "unelevated") + " dense no-caps size=xs").classes(
                                    "text-rose-300 border-rose-400/50 px-2 shrink-0" if is_applied else "bg-amber-700 text-white px-2.5 shrink-0"
                                )

                _templates_results()

    def _refresh_all_powers() -> None:
        _active_section.refresh()
        _fof_results.refresh()
        if lib_state["bestiary_loaded"]:
            _bestiary_results.refresh()
        if lib_state["templates_loaded"]:
            _templates_results.refresh()

    return _refresh_all_powers, _ensure_all_loaded
