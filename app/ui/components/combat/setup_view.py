"""
AI Helper Docstring
Purpose: Setup Mode view for the Combat Tracker. Lets GMs add combatants from the Creature Catalog, System Stat Blocks, My Characters, or Custom/PC forms; create named Initiative Groups; drag-and-drop combatants directly between Individual and Group cards (via `wire_cross_container_sortable`); toggle Keep pins, Wave/Hidden flags, and Dispositions; roll initiative; and Clear Non-Keeps.
Interactions:
- `app.services.combat_engine`: `roll_initiatives`, `move_combatant_to_group`, `clear_non_keeps`.
- `app.ui.components.sheet.reorder_ui`: `render_drag_handle`, `wire_cross_container_sortable`.
- `app.ui.components.combat.{picker_dialog, quick_modals}`: dialogs for adding/editing combatants and viewing stat blocks.
"""

from __future__ import annotations

import uuid
from typing import Any, Awaitable, Callable

from nicegui import ui

from app.schemas.card_systems import DAGGERHEART_DPCGL_FOOTER, DRAW_STEEL_CREATOR_LICENSE_FOOTER
from app.schemas.combat import CombatEncounterState, Combatant, InitiativeGroup
from app.services.combat_conditions import (
    is_daggerheart_style,
    is_draw_steel_style,
    is_sra2_style,
    show_dr_by_default,
)
from app.services.combat_difficulty import (
    is_shadowdark_style,
    monster_role_badge_label,
    normalize_cr,
    supports_difficulty_calculator,
)
from app.services.combat_engine import (
    clear_non_keeps,
    move_combatant_to_group,
    roll_draw_steel_first_side,
    roll_initiatives,
)
from app.ui.components.combat.difficulty_panel import render_difficulty_panel
from app.ui.components.combat.picker_dialog import (
    open_catalog_picker_dialog,
    open_my_characters_picker_dialog,
)
from app.ui.components.combat.quick_modals import (
    open_combatant_editor_dialog,
    open_stat_block_dialog,
)
from app.ui.components.sheet.reorder_ui import (
    render_drag_handle,
    wire_cross_container_sortable,
)
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]

_DISP_CYCLE = {"friendly": "neutral", "neutral": "enemy", "enemy": "friendly"}
_DISP_STYLE = {
    "friendly": ("Friendly", "green-9", "border-l-emerald-500"),
    "neutral": ("Neutral", "amber-9", "border-l-amber-400"),
    "enemy": ("Enemy", "red-9", "border-l-rose-500"),
}


def render_source_link(
    c: Combatant,
    encounter_id: str,
    system_style: str,
    user,
) -> None:
    """Render the compact new-tab link / stat-block viewer button for a combatant."""
    if c.source_kind == "creature" and c.source_id:
        with ui.link(target=f"/creatures/{c.source_id}", new_tab=True).classes("no-underline"):
            ui.button(icon="open_in_new", color=None).props("flat round dense size=xs").classes(
                "text-cyan-300"
            ).tooltip("Open Creature Catalog stat block in new tab")
    elif c.source_kind == "character" and c.source_id:
        with ui.link(target=f"/character/{c.source_id}", new_tab=True).classes("no-underline"):
            ui.button(icon="open_in_new", color=None).props("flat round dense size=xs").classes(
                "text-emerald-300"
            ).tooltip("Open character sheet in new tab")
    elif c.stat_block_md:
        ui.button(
            icon="menu_book",
            on_click=lambda comp=c: open_stat_block_dialog(comp, encounter_id, system_style, user),
            color=None,
        ).props("flat round dense size=xs").classes("text-indigo-300").tooltip(
            "View System Stat Block (with New Tab & Save to Catalog)"
        )


def render_setup_view(
    *,
    encounter_id: str,
    system_style: str,
    user,
    get_state: Callable[[], CombatEncounterState],
    save_state: SaveStateFn,
    on_import_keeps: Callable[[], None] | None = None,
) -> None:
    """Render the Setup Mode workspace (add combatants, create groups, drag-to-group, roll init)."""
    state = get_state()
    sra2_mode = is_sra2_style(system_style)
    draw_steel_mode = is_draw_steel_style(system_style)
    daggerheart_mode = is_daggerheart_style(system_style)
    shadowdark_mode = is_shadowdark_style(system_style)
    show_calc = supports_difficulty_calculator(system_style)
    show_dr = show_dr_by_default(system_style) or any(c.dr > 0 for c in state.combatants)
    die_sides = 6 if sra2_mode else 20

    def _open_group_dialog(editing: InitiativeGroup | None = None) -> None:
        narrative_group = sra2_mode or draw_steel_mode or daggerheart_mode
        grp_title = (
            ("Edit Narration Group" if editing else "New Narration Group")
            if sra2_mode
            else ("Edit Initiative Group" if editing else "New Initiative Group")
        )
        with ui.dialog() as dlg, ui.card().classes("w-80").style(DIALOG_CARD_STYLE):
            ui.label(grp_title).classes("text-lg font-bold text-white mb-2")
            gname_in = ui.input(
                "Group Name",
                value=editing.name if editing else "",
                placeholder="e.g. Security Squad, Gangers…" if sra2_mode else "e.g. Pack Alpha, Archers…",
            ).props("dense outlined autofocus").classes("w-full")
            gmod_in = (
                None
                if narrative_group
                else ui.number(
                    "Group Init Mod",
                    value=editing.init_mod if editing else 0,
                    step=1,
                ).props("dense outlined").classes("w-full mt-1")
            )
            ginit_in = (
                None
                if narrative_group
                else ui.number(
                    "Shared Initiative (optional)",
                    value=editing.initiative if editing else None,
                    step=1,
                ).props("dense outlined").classes("w-full mt-1")
            )

            async def _confirm():
                nm = (gname_in.value or "").strip()
                if not nm:
                    notify_error("Group name is required.")
                    return
                live = get_state().model_copy(deep=True)
                init_val = int(ginit_in.value) if (ginit_in is not None and ginit_in.value not in (None, "")) else None
                mod_val = int(gmod_in.value or 0) if gmod_in is not None else 0
                if editing is not None:
                    for g in live.init_groups:
                        if g.id == editing.id:
                            g.name = nm[:80]
                            g.init_mod = mod_val
                            g.initiative = init_val
                    if init_val is not None:
                        for c in live.combatants:
                            if c.group_id == editing.id:
                                c.initiative = init_val
                else:
                    live.init_groups.append(
                        InitiativeGroup(
                            id=str(uuid.uuid4()),
                            name=nm[:80],
                            init_mod=mod_val,
                            initiative=init_val,
                        )
                    )
                await save_state(live)
                dlg.close()

            gname_in.on("keydown.enter", _confirm)
            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Save" if editing else "Create", on_click=_confirm).props("unelevated color=primary")
        dlg.open()

    async def _roll_init(reroll_all: bool) -> None:
        live = get_state()
        rolled = roll_initiatives(live, reroll_all=reroll_all, die_sides=die_sides, include_hidden=True)
        await save_state(rolled)
        notify_success("Rolled initiative" + (" (all)" if reroll_all else " (missing)"))

    async def _clear_non_keeps() -> None:
        live = get_state()
        non_keeps = sum(1 for c in live.combatants if not c.keep)
        if non_keeps == 0:
            notify_error("No non-Keep combatants to clear.")
            return
        await save_state(clear_non_keeps(live, reset_round=True))
        notify_success(f"Cleared {non_keeps} non-Keep combatant(s)")

    async def _delete_group(gid: str) -> None:
        live = get_state().model_copy(deep=True)
        live.init_groups = [g for g in live.init_groups if g.id != gid]
        for c in live.combatants:
            if c.group_id == gid:
                c.group_id = None
        await save_state(live)

    async def _update_group_init(gid: str, val: Any) -> None:
        live = get_state().model_copy(deep=True)
        init_v = int(val) if val not in (None, "") else None
        for g in live.init_groups:
            if g.id == gid:
                g.initiative = init_v
        for c in live.combatants:
            if c.group_id == gid:
                c.initiative = init_v
        await save_state(live)

    async def _toggle_field(cid: str, field: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                setattr(c, field, not bool(getattr(c, field)))
        await save_state(live)

    async def _cycle_disposition(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.disposition = _DISP_CYCLE.get(c.disposition, "enemy")  # type: ignore[assignment]
        await save_state(live)

    async def _set_combatant_init(cid: str, val: Any) -> None:
        live = get_state().model_copy(deep=True)
        init_v = int(val) if val not in (None, "") else None
        for c in live.combatants:
            if c.id == cid:
                c.initiative = init_v
        await save_state(live)

    async def _assign_group(cid: str, gid: str | None) -> None:
        live = get_state()
        await save_state(move_combatant_to_group(live, cid, gid))

    async def _duplicate_combatant(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        src = next((c for c in live.combatants if c.id == cid), None)
        if src is None:
            return
        idx = next(i for i, c in enumerate(live.combatants) if c.id == cid)
        live.combatants.insert(idx + 1, src.model_copy(deep=True, update={"id": str(uuid.uuid4())}))
        await save_state(live)

    async def _delete_combatant(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        live.combatants = [c for c in live.combatants if c.id != cid]
        await save_state(live)

    async def _on_drag_move(cid: str, target_gid: str | None, new_order: list[str]) -> None:
        live = get_state()
        await save_state(move_combatant_to_group(live, cid, target_gid, new_order))

    # --- Setup Action Toolbar ---
    with ui.card().classes("w-full p-3 mb-3"):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button(
                    "Add from Catalog / Stat Blocks",
                    icon="library_add",
                    on_click=lambda: open_catalog_picker_dialog(get_state, system_style, user, save_state),
                ).props("unelevated dense color=primary")
                ui.button(
                    "Add Custom / PC",
                    icon="person_add",
                    on_click=lambda: open_combatant_editor_dialog(get_state, system_style, save_state),
                ).props("unelevated dense color=indigo-8")
                ui.button(
                    "Add from My Characters",
                    icon="badge",
                    on_click=lambda: open_my_characters_picker_dialog(get_state, system_style, user, save_state),
                    color=None,
                ).props("outline dense").classes("text-emerald-300")
                ui.button(
                    "New Group",
                    icon="workspaces",
                    on_click=lambda: _open_group_dialog(None),
                    color=None,
                ).props("outline dense").classes("text-cyan-300")
                if on_import_keeps is not None:
                    ui.button(
                        "Import Keeps",
                        icon="group_add",
                        on_click=on_import_keeps,
                        color=None,
                    ).props("outline dense").classes("text-amber-300").tooltip(
                        "Import Keep PCs / party NPCs from another saved encounter"
                    )

            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                if daggerheart_mode:
                    ui.badge("Spotlight Play • No Initiative", color="deep-purple-8").classes("text-[11px]")
                    ui.badge(f"Fear {state.daggerheart.fear}/12", color="purple-9").props("outline").classes("text-[11px] font-mono")
                elif draw_steel_mode:
                    first_lbl = "Heroes First" if state.draw_steel.first_side == "heroes" else "Director First"
                    roll_sfx = f" (d10: {state.draw_steel.first_side_roll})" if state.draw_steel.first_side_roll else ""
                    ui.badge(f"{first_lbl}{roll_sfx}", color="teal-9" if state.draw_steel.first_side == "heroes" else "pink-10").classes("text-[11px]")

                    async def _roll_ds_first() -> None:
                        updated, r_val, who = roll_draw_steel_first_side(get_state())
                        await save_state(updated)
                        notify_success(f"Rolled d10: {r_val} → {'Heroes' if who == 'heroes' else 'Director'} go first!")

                    ui.button(
                        "Roll First Side (d10)",
                        icon="casino",
                        on_click=_roll_ds_first,
                        color=None,
                    ).props("flat dense no-caps").classes("text-amber-300 text-xs")
                elif sra2_mode:
                    ui.badge("Narrative Order • No Init Rolls", color="cyan-9").classes("text-[11px]")
                    ui.badge(f"Planning {state.sra2.planning_pool}E", color="amber-9").props("outline").classes("text-[11px] font-mono")
                else:
                    ui.button(
                        f"Roll Missing (d{die_sides})",
                        icon="casino",
                        on_click=lambda: _roll_init(False),
                        color=None,
                    ).props("flat dense").classes("text-amber-300 text-xs")
                    ui.button(
                        "Roll All",
                        icon="refresh",
                        on_click=lambda: _roll_init(True),
                        color=None,
                    ).props("flat dense").classes("text-slate-300 text-xs")
                ui.button(
                    "Clear (Skip Keeps)",
                    icon="cleaning_services",
                    on_click=_clear_non_keeps,
                    color=None,
                ).props("flat dense").classes("text-red-400 text-xs").tooltip(
                    "Remove all combatants not marked Keep and reset to Round 1"
                )

    # --- Live Combat Difficulty Calculator Panel (hidden for unsupported systems like SRA2) ---
    if show_calc:
        render_difficulty_panel(
            system_style=system_style,
            get_state=get_state,
            save_state=save_state,
            on_edit_combatant=lambda cid: open_combatant_editor_dialog(
                get_state, system_style, save_state, editing_id=cid
            ),
        )

    if not state.combatants and not state.init_groups:
        with ui.card().classes("w-full p-8 text-center"):
            ui.icon("sports_martial_arts", size="lg").classes("text-indigo-400 mx-auto mb-2")
            ui.label("No combatants in this encounter yet.").classes("text-base font-semibold text-slate-200")
            ui.label(
                "Add monsters from the Creature Catalog / System Stat Blocks, import your PCs, "
                "or create Initiative Groups and drag combatants into them."
            ).classes("text-xs text-gray-400 mt-1")
        if draw_steel_mode:
            ui.label(DRAW_STEEL_CREATOR_LICENSE_FOOTER).classes(
                "w-full text-center text-[11px] text-slate-500 pt-3 pb-2"
            )
        elif daggerheart_mode:
            ui.label(DAGGERHEART_DPCGL_FOOTER).classes(
                "w-full text-center text-[11px] text-slate-500 pt-3 pb-2"
            )
        return

    # --- Render Combatant Setup Row Helper ---
    def _render_setup_row(c: Combatant, drop_col, row_el_map: dict[int, str], in_group: bool) -> None:
        disp_lbl, disp_col, border_cls = _DISP_STYLE.get(c.disposition, _DISP_STYLE["enemy"])
        dim_cls = " opacity-60" if not c.visible else ""
        with drop_col, ui.row().classes(
            f"w-full items-center justify-between gap-2 px-2 py-1.5 mb-1 rounded bg-slate-900/70 "
            f"border border-gray-800 border-l-4 {border_cls}{dim_cls} flex-wrap"
        ) as row:
            row_el_map[row.id] = c.id
            with ui.row().classes("items-center gap-1.5 flex-1 min-w-[200px] flex-wrap"):
                render_drag_handle(tooltip="Drag to reorder or move between initiative groups")
                ui.button(
                    disp_lbl,
                    on_click=lambda cid=c.id: _cycle_disposition(cid),
                    color=disp_col,
                ).props("unelevated dense no-caps size=xs").classes("text-[10px] px-1.5").tooltip(
                    "Click to cycle Friendly / Neutral / Enemy"
                )
                ui.label(c.name).classes("text-sm font-semibold text-white")
                render_source_link(c, encounter_id, system_style, user)
                if show_calc:
                    norm_cr = normalize_cr(c.cr)
                    if daggerheart_mode:
                        adv_t = c.dh.adv_type
                        if adv_t == "environment":
                            ui.badge(f"T{c.dh.tier} {c.dh.env_type or 'Environment'} • 0 BP", color="teal-9").props("outline").classes(
                                "text-[10px] font-mono text-teal-200"
                            )
                        elif adv_t == "hero" or (c.disposition == "friendly" and c.level is not None):
                            ui.badge(f"Lv {c.level or 1} Hero · T{c.dh.tier}", color="green-9").props("outline").classes(
                                "text-[10px] font-mono text-emerald-300"
                            )
                        else:
                            bp_map = {
                                "minion": "1 BP/grp", "social": "1 BP", "support": "1 BP",
                                "horde": "2 BP", "ranged": "2 BP", "skulk": "2 BP", "standard": "2 BP",
                                "leader": "3 BP", "bruiser": "4 BP", "solo": "5 BP",
                            }
                            bp_s = bp_map.get(adv_t, "2 BP")
                            t_lbl = f"T{c.dh.tier} {adv_t.title()}" + (f" (×{c.dh.minion_count})" if adv_t == "minion" else "")
                            b_col = "red-10" if adv_t == "solo" else ("purple-9" if adv_t in {"leader", "bruiser"} else "blue-grey-8")
                            ui.badge(f"{t_lbl} • {bp_s}", color=b_col).props("outline").classes("text-[10px] font-mono text-slate-200")
                    elif draw_steel_mode:
                        org_lbl = c.ds.organization.title()
                        if c.disposition == "friendly" and c.level is not None:
                            ui.badge(f"Lvl {c.level} {org_lbl}", color="green-4").props("outline").classes(
                                "text-[10px] font-mono text-emerald-300"
                            )
                        else:
                            if c.ds.ev > 0:
                                ev_txt = f"L{c.level or '?'} {org_lbl} • EV {c.ds.ev}"
                                ui.badge(ev_txt, color="pink-4" if c.ds.organization in {"leader", "solo"} else "blue-grey-4").props("outline").classes(
                                    "text-[10px] font-mono text-slate-200"
                                )
                            elif c.disposition == "enemy" or c.calc_inclusion == "enemy":
                                ui.button(
                                    "EV ?",
                                    on_click=lambda cid=c.id: open_combatant_editor_dialog(
                                        get_state, system_style, save_state, editing_id=cid
                                    ),
                                    color=None,
                                ).props("flat dense no-caps size=xs").classes("text-[10px] font-mono text-amber-400 px-1")
                    elif shadowdark_mode:
                        if c.level is not None:
                            lv_lbl = f"Lv {c.level}" if c.disposition == "friendly" else f"LV {c.level}"
                            ui.badge(lv_lbl, color="purple-9").props("outline").classes("text-[10px] font-mono")
                        elif c.disposition == "enemy" or c.calc_inclusion == "enemy":
                            ui.button(
                                "LV ?",
                                on_click=lambda cid=c.id: open_combatant_editor_dialog(
                                    get_state, system_style, save_state, editing_id=cid
                                ),
                                color=None,
                            ).props("flat dense no-caps size=xs").classes(
                                "text-[10px] font-mono text-amber-400 px-1"
                            ).tooltip("Monster LV missing — click to set for difficulty calculator")
                    else:
                        if c.level is not None and (c.disposition == "friendly" or c.calc_inclusion == "party"):
                            ui.badge(f"Lv {c.level}", color="green-4").props("outline").classes(
                                "text-[10px] font-mono text-emerald-300"
                            )
                        elif norm_cr is not None:
                            cr_txt = f"CR {norm_cr}"
                            role_lbl = monster_role_badge_label(c.monster_role, c.heroic_level)
                            if role_lbl:
                                cr_txt += f" {role_lbl}"
                            cr_col = "amber-4" if c.monster_role != "standard" else "blue-grey-4"
                            ui.badge(cr_txt, color=cr_col).props("outline").classes("text-[10px] font-mono text-slate-200")
                        elif c.disposition == "enemy" or c.calc_inclusion == "enemy":
                            ui.button(
                                "CR ?",
                                on_click=lambda cid=c.id: open_combatant_editor_dialog(
                                    get_state, system_style, save_state, editing_id=cid
                                ),
                                color=None,
                            ).props("flat dense no-caps size=xs").classes(
                                "text-[10px] font-mono text-amber-400 px-1"
                            ).tooltip("CR missing — click to set for difficulty calculator")

                    if c.calc_inclusion == "party":
                        ui.badge("+Party", color="green-9").classes("text-[10px]").tooltip(
                            "Included on Party side in difficulty calculator"
                        )
                    elif c.calc_inclusion == "enemy":
                        ui.badge("+Enemy", color="red-9").classes("text-[10px]").tooltip(
                            "Included on Enemy side in difficulty calculator"
                        )
                    elif c.calc_inclusion == "exclude":
                        ui.badge("Excluded", color="grey-8").props("outline").classes("text-[10px] text-gray-400").tooltip(
                            "Excluded from difficulty calculator"
                        )
                if not c.visible:
                    ui.badge("Hidden Wave", color="grey-8").props("outline").classes("text-[10px]")

            # Stats summary
            with ui.row().classes("items-center gap-2 text-xs text-gray-300 no-wrap"):
                if daggerheart_mode:
                    if c.dh.adv_type == "environment":
                        diff_s = c.dh.difficulty_label or str(c.dh.difficulty or "11")
                        ui.badge(f"Diff {diff_s}", color="cyan-9").classes("text-[11px] font-mono")
                    elif c.dh.adv_type == "minion":
                        ui.badge(f"Minions {c.dh.minion_alive}/{c.dh.minion_count} ({c.dh.minion_threshold or 3})", color="blue-grey-8").classes(
                            "text-[11px] font-mono"
                        )
                        ui.badge(f"Diff {c.dh.difficulty or c.ac}", color="indigo-9").classes("text-[11px] font-mono")
                    else:
                        ui.badge(f"HP {c.dh.hp_marked}/{c.hp_max}", color="grey-9").classes("text-[11px] font-mono")
                        if c.dh.stress_max > 0:
                            ui.badge(f"Str {c.dh.stress_marked}/{c.dh.stress_max}", color="amber-9").classes("text-[11px] font-mono")
                        ui.badge(
                            f"{'Ev' if c.dh.adv_type == 'hero' else 'Diff'} {c.dh.difficulty or c.ac}",
                            color="indigo-9",
                        ).classes("text-[11px] font-mono")
                        if c.dh.major_threshold is not None and c.dh.severe_threshold is not None:
                            ui.label(f"T {c.dh.major_threshold}/{c.dh.severe_threshold}").classes(
                                "text-[11px] font-mono text-gray-400"
                            )
                elif draw_steel_mode:
                    if c.ds.organization == "minion":
                        ui.badge(
                            f"Squad {c.ds.minion_count}×{c.ds.minion_stamina_each} ({c.hp_current}/{c.hp_max})",
                            color="pink-10",
                        ).classes("text-[11px] font-mono")
                    elif c.ds.organization == "terrain":
                        if c.hp_max > 0:
                            ui.badge(f"Stam {c.hp_current}/{c.hp_max}", color="amber-9").classes("text-[11px] font-mono")
                        ui.badge("Terrain", color="amber-9").props("outline").classes("text-[10px]")
                    else:
                        st_s = f"Stam {c.hp_current}/{c.hp_max}" + (f" +{c.hp_temp}" if c.hp_temp > 0 else "")
                        ui.badge(st_s, color="grey-9").classes("text-[11px] font-mono")
                    if c.ds.organization != "terrain":
                        ui.label(f"Spd {c.ds.speed} · Stb {c.ds.stability}").classes(
                            "text-[11px] font-mono text-gray-400"
                        )
                elif sra2_mode:
                    arch_map = {"pc": ("PC", "green-4"), "prime_npc": ("Prime", "purple-3"), "regular_npc": ("NPC", "blue-grey-4")}
                    a_lbl, a_col = arch_map.get(c.sra2.archetype, ("NPC", "blue-grey-4"))
                    ui.badge(a_lbl, color=a_col).props("outline").classes("text-[10px] font-mono")
                    if c.sra2.init_tier > 0:
                        r_sfx = "" if c.sra2.init_realm == "all" else f" {c.sra2.init_realm.upper()}"
                        ui.badge(f"⚡ T{c.sra2.init_tier}{r_sfx}", color="cyan-9").classes("text-[10px] font-mono")
                    if c.sra2.archetype in ("pc", "prime_npc"):
                        ui.badge(f"E:{c.sra2.edge_current}", color="amber-9").props("outline").classes("text-[10px] font-mono")
                    ui.badge(f"Arm {c.sra2.armor}", color="cyan-9").classes("text-[11px] font-mono")
                    ui.label(f"P {'/'.join(str(x) for x in c.sra2.phys_thresholds)}").classes(
                        "text-[11px] font-mono text-gray-400"
                    )
                else:
                    hp_s = f"HP {c.hp_current}/{c.hp_max}" + (f" +{c.hp_temp}" if c.hp_temp > 0 else "")
                    ui.badge(hp_s, color="grey-9").classes("text-[11px] font-mono")
                    ui.badge(f"AC {c.ac}", color="indigo-9").classes("text-[11px] font-mono")
                    if show_dr and c.dr > 0:
                        ui.badge(f"DR {c.dr}", color="lime-9").classes("text-[11px] font-mono")

                if not draw_steel_mode and not daggerheart_mode and not sra2_mode:
                    if not in_group:
                        init_num = ui.number(
                            value=c.initiative,
                            placeholder=f"Init ({c.init_mod:+d})",
                            step=1,
                        ).props("dense outlined").classes("w-24 text-xs")
                        init_num.on("blur", lambda _, inp=init_num, cid=c.id: _set_combatant_init(cid, inp.value))
                    else:
                        ui.label(f"mod {c.init_mod:+d}").classes("text-[11px] text-gray-500 font-mono")

            # Quick controls: Keep, Visibility, Group assign menu, Edit, Duplicate, Delete
            with ui.row().classes("items-center gap-0.5 no-wrap"):
                ui.button(
                    icon="push_pin",
                    on_click=lambda cid=c.id: _toggle_field(cid, "keep"),
                    color=None,
                ).props("flat round dense size=xs").classes(
                    "text-amber-400" if c.keep else "text-gray-600"
                ).tooltip("Keep pinned (survives Clear & Copy Keeps)" if c.keep else "Pin as Keep (PC / party NPC)")

                ui.button(
                    icon="visibility" if c.visible else "visibility_off",
                    on_click=lambda cid=c.id: _toggle_field(cid, "visible"),
                    color=None,
                ).props("flat round dense size=xs").classes(
                    "text-cyan-300" if c.visible else "text-gray-500"
                ).tooltip("Visible in Play Mode (click to hide as Wave)" if c.visible else "Hidden Wave (click to show)")

                if state.init_groups:
                    grp_btn = ui.button(icon="workspaces", color=None).props("flat round dense size=xs").classes(
                        "text-indigo-300"
                    ).tooltip("Assign to Initiative Group")
                    with grp_btn, ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                        ui.menu_item(
                            "Individual (No Group)",
                            on_click=lambda cid=c.id: _assign_group(cid, None),
                        ).props("dense")
                        for g in state.init_groups:
                            ui.menu_item(
                                g.name,
                                on_click=lambda cid=c.id, gid=g.id: _assign_group(cid, gid),
                            ).props("dense")

                ui.button(
                    icon="edit",
                    on_click=lambda cid=c.id: open_combatant_editor_dialog(
                        get_state, system_style, save_state, editing_id=cid
                    ),
                ).props("flat round dense size=xs color=primary").tooltip("Edit combatant")
                ui.button(
                    icon="content_copy",
                    on_click=lambda cid=c.id: _duplicate_combatant(cid),
                    color=None,
                ).props("flat round dense size=xs").classes("text-slate-400").tooltip("Duplicate combatant")
                ui.button(
                    icon="delete",
                    on_click=lambda cid=c.id: _delete_combatant(cid),
                    color=None,
                ).props("flat round dense size=xs").classes("text-red-400").tooltip("Remove combatant")

    # --- Drag-and-Drop Group Cards + Individual Zone ---
    zones: list[tuple[Any, str | None]] = []
    all_row_el_map: dict[int, str] = {}
    valid_gids = {g.id for g in state.init_groups}

    if state.init_groups:
        grp_hdr_txt = (
            "Narration Groups (drag NPCs into a group to share one GM narration)"
            if sra2_mode
            else "Initiative Groups (drag combatants into a group to share one initiative turn)"
        )
        ui.label(grp_hdr_txt).classes("text-xs font-semibold uppercase tracking-wider text-cyan-400 mb-1")
        for g in state.init_groups:
            g_members = [c for c in state.combatants if c.group_id == g.id]
            with ui.card().classes("w-full p-2.5 mb-2 border border-cyan-900/60 bg-slate-900/40"):
                with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-1.5"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("workspaces", size="xs").classes("text-cyan-400")
                        ui.label(g.name).classes("text-sm font-bold text-white")
                        ui.badge(f"{len(g_members)} member{'s' if len(g_members) != 1 else ''}", color="cyan-9").classes(
                            "text-[10px]"
                        )
                        if draw_steel_mode:
                            grp_ev = sum(int(m.ds.ev or 0) for m in g_members)
                            ui.badge(f"Group EV {grp_ev}", color="pink-10").props("outline").classes("text-[10px] font-mono")
                        elif sra2_mode:
                            ui.badge("1 GM Narration", color="cyan-9").props("outline").classes("text-[10px]")
                        elif not daggerheart_mode:
                            ui.label(f"(mod {g.init_mod:+d})").classes("text-xs text-gray-400 font-mono")
                    with ui.row().classes("items-center gap-1"):
                        if not draw_steel_mode and not daggerheart_mode and not sra2_mode:
                            g_init_in = ui.number(
                                value=g.initiative,
                                placeholder="Group Init",
                                step=1,
                            ).props("dense outlined").classes("w-24 text-xs")
                            g_init_in.on("blur", lambda _, inp=g_init_in, gid=g.id: _update_group_init(gid, inp.value))
                        ui.button(
                            icon="edit",
                            on_click=lambda grp=g: _open_group_dialog(grp),
                        ).props("flat round dense size=xs color=primary").tooltip("Edit group")
                        ui.button(
                            icon="delete",
                            on_click=lambda gid=g.id: _delete_group(gid),
                            color=None,
                        ).props("flat round dense size=xs").classes("text-red-400").tooltip(
                            "Delete group (members become Individual)"
                        )

                drop_col = ui.column().classes("w-full gap-0 min-h-[28px]")
                for c in g_members:
                    _render_setup_row(c, drop_col, all_row_el_map, in_group=True)
                if not g_members:
                    ui.label("Empty group — drag combatants here.").classes("text-xs text-gray-500 italic py-1 pl-2")
                zones.append((drop_col, g.id))

    # Individual / Ungrouped drop zone (always shown so members can be dragged out of groups too).
    ungrouped = [c for c in state.combatants if not c.group_id or c.group_id not in valid_gids]
    with ui.card().classes("w-full p-2.5 mb-2 border border-gray-800 bg-slate-900/20"):
        with ui.row().classes("w-full items-center justify-between mb-1.5"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("person", size="xs").classes("text-gray-400")
                ui.label("Individual Combatants").classes("text-sm font-semibold text-gray-200")
                ui.badge(str(len(ungrouped)), color="grey-8").classes("text-[10px]")
            if state.init_groups:
                ui.label("Drag into any group above, or keep solo").classes("text-[11px] text-gray-500")

        ind_col = ui.column().classes("w-full gap-0 min-h-[28px]")
        for c in ungrouped:
            _render_setup_row(c, ind_col, all_row_el_map, in_group=False)
        if not ungrouped:
            ui.label("All combatants are currently assigned to groups — drag here to ungroup.").classes(
                "text-xs text-gray-500 italic py-1 pl-2"
            )
        zones.append((ind_col, None))

    wire_cross_container_sortable(zones, all_row_el_map, "combat-setup-groups", _on_drag_move)

    if draw_steel_mode:
        ui.label(DRAW_STEEL_CREATOR_LICENSE_FOOTER).classes(
            "w-full text-center text-[11px] text-slate-500 pt-3 pb-2"
        )
    elif daggerheart_mode:
        ui.label(DAGGERHEART_DPCGL_FOOTER).classes(
            "w-full text-center text-[11px] text-slate-500 pt-3 pb-2"
        )
