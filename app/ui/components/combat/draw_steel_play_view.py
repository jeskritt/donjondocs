"""
AI Helper Docstring
Purpose: Dedicated Play Mode UI for Draw Steel encounters (`render_draw_steel_play_view`). Implements Draw Steel's alternating side-activation turn system as a two-column board (Heroes left, Director monster groups right), with 1d10 First Side rolling, sticky Director's Malice pool + auto-matched Monster Family Malice Features drawer, unified Minion Squad shared Stamina pools with alive pips & Captain badges, Solo 2-turn non-consecutive tracking, Leader/Solo Villain Actions pips, Last-Stand Stamina optional rule, and Hidden Waves reveal.
Interactions:
- `app.services.combat_engine`: all pure Draw Steel play mutations (`build_draw_steel_side_slots`, `roll_draw_steel_first_side`, `start_draw_steel_combat_malice`, `activate_draw_steel_slot`, `end_draw_steel_turn`, `toggle_draw_steel_slot_acted`, `toggle_draw_steel_villain_action`, `start_draw_steel_next_round`, `apply_last_stand_stamina`, `minions_alive_count`, `draw_steel_stamina_status`).
- `app.services.stat_block_library.list_draw_steel_malice_sets`: loads Basic Malice + 63 monster family Malice feature sets.
- `app.ui.components.combat.quick_modals`: `open_draw_steel_stamina_dialog`, `open_quick_conditions_dialog`, `open_stat_block_dialog`, `open_combatant_editor_dialog`.
- Dispatched from `app.ui.components.combat.play_view.render_play_view`.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.schemas.card_systems import DRAW_STEEL_CREATOR_LICENSE_FOOTER
from app.schemas.combat import CombatEncounterState, Combatant
from app.services.combat_engine import (
    DrawSteelSlot,
    activate_draw_steel_slot,
    apply_last_stand_stamina,
    build_draw_steel_side_slots,
    compute_draw_steel_avg_victories,
    draw_steel_stamina_status,
    end_draw_steel_turn,
    living_hero_count,
    minions_alive_count,
    roll_draw_steel_first_side,
    start_draw_steel_combat_malice,
    start_draw_steel_next_round,
    toggle_draw_steel_slot_acted,
    toggle_draw_steel_villain_action,
)
from app.services.session import service_session
from app.services.stat_block_library import list_draw_steel_malice_sets
from app.ui.components.combat.quick_modals import (
    open_combatant_editor_dialog,
    open_draw_steel_stamina_dialog,
    open_quick_conditions_dialog,
    open_stat_block_dialog,
)
from app.ui.components.combat.setup_view import render_source_link
from app.ui.components.sheet.helpers import render_plain_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]


def _stamina_badge_color(status: str) -> str:
    return {
        "healthy": "teal-9",
        "winded": "amber-9",
        "dying": "red-9",
        "dead": "grey-9",
        "down": "grey-9",
    }.get(status, "grey-9")


def render_draw_steel_play_view(
    *,
    encounter_id: str,
    system_style: str,
    user,
    ui_state: dict,
    get_state: Callable[[], CombatEncounterState],
    save_state: SaveStateFn,
    on_switch_to_setup: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Render Draw Steel's alternating side-activation Play Mode board & Malice tracker."""
    state = get_state()
    ds = state.draw_steel
    hero_slots, director_slots, terrain_list = build_draw_steel_side_slots(state, include_hidden=False)
    hidden_combatants = [c for c in state.combatants if not c.visible]

    heroes_ready = [s for s in hero_slots if s.is_ready]
    director_ready = [s for s in director_slots if s.is_ready]
    round_complete = (
        bool(hero_slots or director_slots)
        and not heroes_ready
        and not director_ready
        and state.active_slot_id is None
    )
    active_slot = next(
        (s for s in hero_slots + director_slots if s.slot_id == state.active_slot_id),
        None,
    )
    living_heroes = living_hero_count(state)
    avg_vic = compute_draw_steel_avg_victories(state)
    start_malice_preview = avg_vic + living_heroes + 1
    next_round_malice_preview = living_heroes + state.round + 1

    async def _roll_first_side() -> None:
        updated, r_val, who = roll_draw_steel_first_side(get_state())
        await save_state(updated)
        notify_success(f"Rolled d10: {r_val} → {'Heroes' if who == 'heroes' else 'Director'} go first!")

    async def _toggle_first_side() -> None:
        live = get_state().model_copy(deep=True)
        nxt = "director" if live.draw_steel.first_side == "heroes" else "heroes"
        live.draw_steel.first_side = nxt
        if live.active_slot_id is None:
            live.draw_steel.current_side = nxt
        await save_state(live)

    async def _adjust_malice(delta: int) -> None:
        live = get_state().model_copy(deep=True)
        live.draw_steel.malice = max(0, min(999, int(live.draw_steel.malice) + delta))
        await save_state(live)

    async def _start_combat_malice() -> None:
        updated, gained = start_draw_steel_combat_malice(get_state())
        await save_state(updated)
        notify_success(f"Start of Combat: +{gained} Malice (total {updated.draw_steel.malice})")

    async def _activate_slot(slot_id: str) -> None:
        updated, notices = activate_draw_steel_slot(get_state(), slot_id)
        await save_state(updated)
        for msg in notices:
            ui.notify(msg, type="info", position="top", timeout=5000, close_button=True)

    async def _end_turn() -> None:
        updated, notices, done_round = end_draw_steel_turn(get_state())
        await save_state(updated)
        for msg in notices:
            ui.notify(msg, type="warning" if "Save Ends" in msg else "info", position="top", timeout=6000, close_button=True)
        if done_round:
            ui.notify(
                f"Round {updated.round} complete! Click Next Round to reset turns and gain Malice.",
                type="positive",
                position="top",
                timeout=5000,
            )

    async def _toggle_acted(slot_id: str) -> None:
        await save_state(toggle_draw_steel_slot_acted(get_state(), slot_id))

    async def _next_round(auto_malice: bool = True) -> None:
        updated, gained = start_draw_steel_next_round(get_state(), auto_add_malice=auto_malice)
        await save_state(updated)
        if gained > 0:
            notify_success(f"Round {updated.round} started (+{gained} Malice → {updated.draw_steel.malice})")
        else:
            notify_success(f"Round {updated.round} started")

    async def _toggle_va(cid: str, idx: int) -> None:
        updated, notice = toggle_draw_steel_villain_action(get_state(), cid, idx)
        await save_state(updated)
        if notice:
            notify_success(notice)

    async def _last_stand() -> None:
        updated, count = apply_last_stand_stamina(get_state())
        if count == 0:
            notify_error("No living enemies above 1 Stamina.")
            return
        await save_state(updated)
        notify_success(f"Last-Stand Stamina applied to {count} enemy unit(s)!")

    async def _reset_combat() -> None:
        live = get_state().model_copy(deep=True)
        live.round = 1
        live.active_slot_id = None
        live.draw_steel.last_activated_slot_id = None
        live.draw_steel.villain_action_used_this_round = False
        live.draw_steel.current_side = live.draw_steel.first_side
        live.draw_steel.malice = 0
        live.draw_steel.malice_combat_started = False
        for g in live.init_groups:
            g.turns_taken_this_round = 0
        for c in live.combatants:
            c.ds.turns_taken_this_round = 0
            c.ds.villain_actions_used = [False, False, False]
        await save_state(live)
        notify_success("Reset Draw Steel encounter to Round 1")

    async def _reveal_hidden(cid: str | None = None) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if cid is None or c.id == cid:
                c.visible = True
        await save_state(live)
        notify_success("Hidden wave revealed")

    async def _open_malice_drawer() -> None:
        async with service_session() as session:
            malice_sets = await list_draw_steel_malice_sets(session, owner_id=user.id)

        present_families: set[str] = set()
        for c in get_state().combatants:
            if c.visible and c.disposition != "friendly" and c.ds.monster_family.strip():
                fam = c.ds.monster_family.strip().lower()
                present_families.add(fam)
                if fam.endswith("s"):
                    present_families.add(fam[:-1])
                else:
                    present_families.add(fam + "s")
        # Put Basic Malice + matching encounter families first!
        matched = [
            m for m in malice_sets
            if m["monster_family"].lower() == "basic" or m["monster_family"].lower() in present_families
        ]
        others = [m for m in malice_sets if m not in matched]

        filter_state = {"q": "", "show_all": not bool(present_families)}

        with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
            "w-full max-w-2xl max-h-[85vh] overflow-y-auto p-5 gap-3"
        ).style(DIALOG_CARD_STYLE):
            @ui.refreshable
            def _malice_body():
                cur_m = int(get_state().draw_steel.malice)
                with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("whatshot", size="sm").classes("text-rose-400")
                        ui.label("Director's Malice Features").classes("text-lg font-bold text-white")
                        ui.badge(f"Malice: {cur_m}", color="pink-10").classes("text-sm font-mono font-bold px-2")
                    with ui.row().classes("items-center gap-1"):
                        ui.button("-1", on_click=lambda: _spend_or_adj(-1), color=None).props("outline dense size=xs").classes("text-slate-300")
                        ui.button("+1", on_click=lambda: _spend_or_adj(1), color=None).props("outline dense size=xs").classes("text-rose-300")
                        ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                    q_in = ui.input(
                        placeholder="Search monster family or Malice feature…",
                        value=filter_state["q"],
                    ).props("dense outlined dark clearable").classes("flex-1 min-w-[180px]")
                    all_sw = ui.switch(
                        "Show all 64 families",
                        value=filter_state["show_all"],
                    ).props("dense").classes("text-xs text-slate-300")

                    def _on_f() -> None:
                        filter_state["q"] = (q_in.value or "").strip().lower()
                        filter_state["show_all"] = bool(all_sw.value)
                        _malice_body.refresh()

                    q_in.on_value_change(lambda _: _on_f())
                    all_sw.on_value_change(lambda _: _on_f())

                pool = (matched + others) if (filter_state["show_all"] or filter_state["q"]) else matched
                q = filter_state["q"]
                if q:
                    pool = [
                        m for m in pool
                        if q in m["name"].lower()
                        or q in m["monster_family"].lower()
                        or any(q in f["name"].lower() or q in f["body_md"].lower() for f in m["features"])
                    ]

                if not pool:
                    ui.label("No Malice features found. Run Admin → Reseed Global Data to load all 64 sets.").classes(
                        "text-xs text-slate-400 py-4"
                    )
                    return

                for mset in pool:
                    is_match = mset["monster_family"].lower() in present_families
                    with ui.expansion(
                        mset["name"] + (" (In Encounter)" if is_match else ""),
                        value=(mset["monster_family"].lower() == "basic" or is_match),
                    ).classes("w-full rounded-lg bg-[#141420] border border-slate-800"):
                        with ui.column().classes("w-full gap-2 p-2"):
                            for feat in mset["features"]:
                                cost_n = int(feat.get("cost_num") or 0)
                                can_afford = cur_m >= cost_n
                                with ui.card().classes("w-full p-2.5 gap-1 bg-slate-900/80 border border-slate-800"):
                                    with ui.row().classes("w-full items-center justify-between gap-2"):
                                        with ui.row().classes("items-center gap-2"):
                                            ui.label(feat["name"]).classes("text-sm font-bold text-white")
                                            ui.badge(feat["cost"], color="pink-10").classes("text-[10px]")
                                        if cost_n > 0:
                                            ui.button(
                                                f"Spend {cost_n}",
                                                on_click=lambda cn=cost_n, fn=feat["name"]: _spend_feature(cn, fn),
                                                color=None,
                                            ).props(
                                                "unelevated dense no-caps size=xs" + ("" if can_afford else " disable")
                                            ).classes("bg-rose-700 hover:bg-rose-600 text-white px-2.5 text-[11px]")
                                    if feat.get("body_md"):
                                        with ui.element("div").classes("text-xs text-slate-300"):
                                            render_plain_markdown(feat["body_md"])

            async def _spend_or_adj(delta: int) -> None:
                await _adjust_malice(delta)
                _malice_body.refresh()

            async def _spend_feature(cost_n: int, fname: str) -> None:
                cur_m = int(get_state().draw_steel.malice)
                if cur_m < cost_n:
                    notify_error(f"Need {cost_n} Malice (currently {cur_m}).")
                    return
                await _adjust_malice(-cost_n)
                notify_success(f"Spent {cost_n} Malice on '{fname}'")
                _malice_body.refresh()

            _malice_body()
        dlg.open()

    # -----------------------------------------------------------------------
    # 1. Sticky Draw Steel Turn, Side-Activation & Malice Control Bar
    # -----------------------------------------------------------------------
    with ui.card().classes(
        "w-full p-3 mb-3 sticky top-[62px] z-30 border border-rose-900/50"
    ).style("background: rgba(24, 18, 32, 0.97); backdrop-filter: blur(8px);"):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
            # Round + Active Turn Banner
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.badge(f"Round {state.round}", color="indigo-8").classes("text-sm font-bold px-2.5 py-1")
                if active_slot is not None:
                    act_col = "teal-8" if active_slot.side == "heroes" else "pink-10"
                    ui.badge(f"ACTING: {active_slot.name}", color=act_col).classes("text-xs font-bold px-2.5 py-1")
                    ui.button(
                        "End Turn",
                        icon="check_circle",
                        on_click=_end_turn,
                        color=None,
                    ).props("unelevated dense no-caps").classes("bg-emerald-600 hover:bg-emerald-500 text-white px-3")
                elif round_complete:
                    ui.badge("ROUND COMPLETE", color="amber-8").classes("text-xs font-bold px-2.5 py-1")
                    ui.button(
                        f"Next Round (+{next_round_malice_preview} Malice)",
                        icon="skip_next",
                        on_click=lambda: _next_round(True),
                        color=None,
                    ).props("unelevated dense no-caps").classes("bg-amber-600 hover:bg-amber-500 text-white px-3")
                elif ds.current_side == "heroes":
                    ui.badge("HEROES' TURN — Pick a Ready Hero", color="teal-9").classes("text-xs font-bold px-2.5 py-1")
                else:
                    ui.badge("DIRECTOR'S TURN — Pick a Monster Group", color="pink-10").classes("text-xs font-bold px-2.5 py-1")

            # Director's Malice Pool Controls
            with ui.row().classes(
                "items-center gap-1.5 px-2.5 py-1 rounded-lg bg-rose-950/50 border border-rose-800/60 flex-wrap"
            ):
                ui.icon("whatshot", size="xs").classes("text-rose-400")
                ui.label("MALICE").classes("text-[10px] font-bold uppercase tracking-wider text-rose-300")
                ui.label(str(ds.malice)).classes("text-xl font-bold font-mono text-white px-1")
                ui.button(icon="remove", on_click=lambda: _adjust_malice(-1), color=None).props(
                    "flat round dense size=xs"
                ).classes("text-slate-300")
                ui.button(icon="add", on_click=lambda: _adjust_malice(1), color=None).props(
                    "flat round dense size=xs"
                ).classes("text-rose-300")
                if not ds.malice_combat_started:
                    ui.button(
                        f"Start Combat (+{start_malice_preview})",
                        on_click=_start_combat_malice,
                        color=None,
                    ).props("unelevated dense no-caps size=xs").classes("bg-rose-700 hover:bg-rose-600 text-white px-2").tooltip(
                        f"Avg Victories ({avg_vic}) + Living Heroes ({living_heroes}) + Round 1"
                    )
                ui.button(
                    "Malice Features",
                    icon="auto_awesome",
                    on_click=_open_malice_drawer,
                    color=None,
                ).props("outline dense no-caps size=xs").classes("text-rose-200 border-rose-700 px-2")

            # First Side + Round Controls + Overflow Menu
            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                first_txt = "Heroes 1st" if ds.first_side == "heroes" else "Director 1st"
                roll_txt = f" (d10:{ds.first_side_roll})" if ds.first_side_roll else ""
                ui.button(
                    f"{first_txt}{roll_txt}",
                    on_click=_toggle_first_side,
                    color=None,
                ).props("outline dense no-caps size=xs").classes("text-slate-300 border-slate-700 px-2").tooltip(
                    "Click to toggle which side starts each round"
                )
                ui.button(
                    "d10",
                    icon="casino",
                    on_click=_roll_first_side,
                    color=None,
                ).props("flat dense no-caps size=xs").classes("text-amber-300").tooltip(
                    "Roll 1d10: 6-10 Heroes first, 1-5 Director first"
                )
                if not round_complete:
                    ui.button(
                        "Next Round",
                        icon="skip_next",
                        on_click=lambda: _next_round(True),
                        color=None,
                    ).props("flat dense no-caps size=xs").classes("text-cyan-300").tooltip(
                        f"Advance to Round {state.round + 1}, reset turns, and gain +{next_round_malice_preview} Malice"
                    )

                more_btn = ui.button(icon="more_vert", color=None).props("flat round dense size=sm").classes("text-slate-300")
                with more_btn, ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                    ui.menu_item("Next Round (without adding Malice)", on_click=lambda: _next_round(False)).props("dense")
                    ui.menu_item("Apply Last-Stand Stamina (1 HP enemies)", on_click=_last_stand).props("dense")
                    ui.separator()
                    ui.menu_item("Reset to Round 1 & Clear Malice", on_click=_reset_combat).props("dense").classes("text-amber-300")

    # Hidden Waves drawer (if any)
    if hidden_combatants:
        with ui.expansion(
            f"Hidden Waves / Reinforcements ({len(hidden_combatants)})",
            icon="visibility_off",
        ).classes("w-full mb-3 bg-slate-900/50 border border-gray-800 rounded"):
            with ui.row().classes("w-full items-center justify-between px-2 pb-2 flex-wrap gap-2"):
                with ui.row().classes("gap-1.5 flex-wrap"):
                    for hc in hidden_combatants:
                        ui.button(
                            f"Reveal {hc.name}",
                            icon="visibility",
                            on_click=lambda cid=hc.id: _reveal_hidden(cid),
                            color=None,
                        ).props("outline dense no-caps size=xs").classes("text-cyan-300 border-cyan-800 px-2")
                ui.button(
                    "Reveal All",
                    icon="visibility",
                    on_click=lambda: _reveal_hidden(None),
                    color=None,
                ).props("unelevated dense no-caps size=xs").classes("bg-cyan-800 text-white px-2.5")

    if not hero_slots and not director_slots and not terrain_list:
        with ui.card().classes("w-full p-8 text-center"):
            ui.label("No visible combatants in Play Mode.").classes("text-base font-semibold text-slate-200")
            if on_switch_to_setup is not None:
                ui.button("Return to Setup", on_click=on_switch_to_setup).props("unelevated color=primary").classes("mt-3")
        return

    # -----------------------------------------------------------------------
    # Member Row Renderer (shared by Heroes & Director cards)
    # -----------------------------------------------------------------------
    def _render_member_row(c: Combatant, *, has_captain: bool = False) -> None:
        st_status = draw_steel_stamina_status(c)
        is_minion = c.ds.organization == "minion"
        is_hero = c.ds.organization == "hero"
        is_defeated = st_status in {"dead", "down"}
        row_op = " opacity-55" if is_defeated else ""

        with ui.column().classes(f"w-full gap-1 p-2 rounded bg-[#141420] border border-slate-800/90{row_op}"):
            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                with ui.row().classes("items-center gap-1.5 flex-wrap min-w-0"):
                    name_cls = "text-sm font-bold line-through text-slate-500" if is_defeated else "text-sm font-bold text-white"
                    ui.label(c.name).classes(name_cls)
                    if c.ds.organization != "hero":
                        org_title = c.ds.organization.title()
                        role_clean = (c.ds.role or "").strip()
                        org_tag = (
                            org_title
                            if (not role_clean or role_clean.lower() == org_title.lower())
                            else f"{org_title} {role_clean}"
                        )
                        ui.badge(org_tag, color="grey-8").props("outline").classes("text-[10px] text-slate-300")
                    if st_status == "winded":
                        ui.badge("WINDED", color="amber-9").classes("text-[9px] font-bold")
                    elif st_status == "dying":
                        ui.badge("DYING", color="red-8").classes("text-[9px] font-bold")
                    elif st_status == "dead":
                        ui.badge("DEAD", color="grey-9").classes("text-[9px] font-bold")
                    render_source_link(c, encounter_id, system_style, user)

                # Right controls: Clickable Stamina + Stats + Quick actions
                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                    if is_minion:
                        alive = minions_alive_count(c)
                        pips = "●" * alive + "○" * max(0, c.ds.minion_count - alive)
                        stam_lbl = f"{alive}/{c.ds.minion_count} ({c.hp_current}/{c.hp_max})"
                        ui.label(pips).classes("text-xs text-rose-400 tracking-tight").tooltip(
                            f"{c.ds.minion_stamina_each} Stamina per minion"
                        )
                    else:
                        temp_s = f" +{c.hp_temp}" if c.hp_temp > 0 else ""
                        stam_lbl = f"Stam {c.hp_current}/{c.hp_max}{temp_s}"
                    ui.button(
                        stam_lbl,
                        on_click=lambda cid=c.id: open_draw_steel_stamina_dialog(get_state, cid, save_state),
                        color=_stamina_badge_color(st_status),
                    ).props("unelevated dense no-caps size=xs").classes("font-mono text-xs px-2")

                    if is_hero and c.ds.recoveries_max > 0:
                        ui.badge(f"Rec {c.ds.recoveries_current}/{c.ds.recoveries_max}", color="cyan-9").classes(
                            "text-[10px] font-mono"
                        )
                    if is_hero and c.ds.heroic_resource_name:
                        ui.badge(
                            f"{c.ds.heroic_resource_name} {c.ds.heroic_resource_current}",
                            color="deep-purple-8",
                        ).classes("text-[10px] font-mono")
                    ui.label(
                        f"Spd {c.ds.speed} · Stb {c.ds.stability}"
                        + (f" · FS {c.ds.free_strike}" if c.ds.free_strike > 0 else "")
                    ).classes("text-[11px] font-mono text-slate-400")

                    ui.button(
                        icon="bolt",
                        on_click=lambda cid=c.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                        color=None,
                    ).props("flat round dense size=xs").classes(
                        "text-amber-400" if c.conditions else "text-slate-500"
                    ).tooltip("Conditions (EoT / Save Ends)")
                    ui.button(
                        icon="edit",
                        on_click=lambda cid=c.id: open_combatant_editor_dialog(get_state, system_style, save_state, editing_id=cid),
                        color=None,
                    ).props("flat round dense size=xs").classes("text-slate-400").tooltip("Edit combatant")

            # Captain bonus callout for Minion Squads
            if is_minion and has_captain and c.ds.with_captain:
                ui.label(f"★ With Captain: {c.ds.with_captain}").classes("text-[11px] text-cyan-300")

            # Active conditions pills
            if c.conditions:
                with ui.row().classes("w-full gap-1 flex-wrap"):
                    for cd in c.conditions:
                        suffix = f" ({cd.rounds_remaining}r)" if cd.rounds_remaining else (f" ({cd.note})" if cd.note else "")
                        ui.badge(f"{cd.name}{suffix}", color="amber-9").classes("text-[10px]")

            # Leader / Solo Villain Actions tracker
            if c.ds.organization in {"leader", "solo"} and not is_defeated:
                with ui.row().classes("w-full items-center gap-1.5 pt-1 border-t border-slate-800/70 flex-wrap"):
                    ui.label("Villain Actions:").classes("text-[10px] font-bold uppercase text-amber-300")
                    for idx in range(3):
                        used = bool(c.ds.villain_actions_used[idx])
                        ui.button(
                            f"VA {idx + 1}" + (" ✓" if used else ""),
                            on_click=lambda cid=c.id, i=idx: _toggle_va(cid, i),
                            color=None,
                        ).props(("flat" if used else "outline") + " dense no-caps size=xs").classes(
                            "text-[10px] px-2 "
                            + ("text-slate-500 line-through" if used else "text-amber-300 border-amber-700")
                        )
                    if ds.villain_action_used_this_round:
                        ui.badge("1/round used", color="amber-9").props("outline").classes("text-[9px]")

    # -----------------------------------------------------------------------
    # Slot Card Renderer (Hero or Director Group)
    # -----------------------------------------------------------------------
    def _render_slot_card(slot: DrawSteelSlot, *, acted_section: bool) -> None:
        is_hero_side = slot.side == "heroes"
        if slot.is_active:
            border = "border-2 border-emerald-400 bg-emerald-950/20" if is_hero_side else "border-2 border-rose-400 bg-rose-950/20"
        elif acted_section:
            border = "border border-slate-800 bg-slate-900/30 opacity-65"
        else:
            border = "border border-slate-700/80 bg-[#1a1a28]"

        with ui.card().classes(f"w-full p-3 gap-2 {border}"):
            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                with ui.row().classes("items-center gap-1.5 flex-wrap"):
                    if slot.is_group:
                        ui.icon("workspaces", size="xs").classes("text-cyan-400")
                    ui.label(slot.name).classes("text-sm font-bold text-white")
                    if slot.is_group and slot.total_ev > 0:
                        ui.badge(f"{slot.total_ev} EV", color="pink-4").props("outline").classes("text-[10px] font-mono")
                    if slot.turns_per_round > 1:
                        ui.badge(f"Solo {slot.turns_taken}/{slot.turns_per_round} turns", color="purple-8").classes("text-[10px]")
                    if slot.has_captain:
                        ui.badge("Captain Active", color="cyan-9").classes("text-[10px]")
                    if slot.just_acted_last and slot.is_ready and not slot.is_active:
                        ui.badge("Acted last turn", color="amber-9").classes("text-[9px]").tooltip(
                            "Solo creatures cannot take two turns in a row while other units can act"
                        )

                with ui.row().classes("items-center gap-1"):
                    if slot.is_active:
                        ui.button(
                            "End Turn",
                            icon="check_circle",
                            on_click=_end_turn,
                            color=None,
                        ).props("unelevated dense no-caps size=sm").classes(
                            "bg-emerald-600 hover:bg-emerald-500 text-white px-3"
                        )
                    elif slot.is_ready and not slot.all_defeated:
                        btn_cls = (
                            "bg-emerald-700 hover:bg-emerald-600 text-white px-2.5"
                            if is_hero_side
                            else "bg-rose-700 hover:bg-rose-600 text-white px-2.5"
                        )
                        ui.button(
                            "Activate",
                            icon="play_arrow",
                            on_click=lambda sid=slot.slot_id: _activate_slot(sid),
                            color=None,
                        ).props("unelevated dense no-caps size=sm").classes(btn_cls)
                    if slot.turns_taken > 0 and not slot.is_active:
                        ui.button(
                            "Re-ready",
                            icon="undo",
                            on_click=lambda sid=slot.slot_id: _toggle_acted(sid),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-slate-400 hover:text-white")

            for member in slot.members:
                _render_member_row(member, has_captain=slot.has_captain)

    # -----------------------------------------------------------------------
    # 2. Two-Column Side-by-Side Board (Heroes Left | Director Right)
    # -----------------------------------------------------------------------
    def _render_side_column(
        *,
        title: str,
        icon: str,
        side_key: str,
        slots: list[DrawSteelSlot],
        accent_border: str,
        header_color: str,
    ) -> None:
        ready = [s for s in slots if s.is_ready and not s.all_defeated]
        acted = [s for s in slots if not s.is_ready and not s.all_defeated]
        defeated = [s for s in slots if s.all_defeated]
        is_my_turn = (active_slot is None and not round_complete and ds.current_side == side_key)

        col_border = f"border-2 {accent_border}" if is_my_turn else "border border-slate-800"
        with ui.card().classes(f"w-full p-3.5 gap-3 bg-[#151522] {col_border}"):
            with ui.row().classes("w-full items-center justify-between"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon(icon, size="sm").classes(header_color)
                    ui.label(title).classes(f"text-base font-bold {header_color}")
                    ui.badge(f"{len(ready)} ready / {len(ready) + len(acted)} active", color="blue-grey-8").classes("text-[11px]")
                if is_my_turn and ready:
                    ui.badge("YOUR PICK", color="green-8" if side_key == "heroes" else "pink-8").classes("text-[10px] font-bold")

            if ready:
                ui.label("Ready to Act").classes("text-[11px] font-bold uppercase tracking-wider text-slate-400")
                for s in ready:
                    _render_slot_card(s, acted_section=False)
            elif not acted and not defeated:
                ui.label("No combatants on this side.").classes("text-xs text-slate-500 italic py-2")

            if acted:
                ui.label("Acted This Round").classes("text-[11px] font-bold uppercase tracking-wider text-slate-500 mt-1")
                for s in acted:
                    _render_slot_card(s, acted_section=True)

            if defeated:
                with ui.expansion(f"Defeated / Down ({len(defeated)})", value=False).classes(
                    "w-full bg-slate-900/40 border border-slate-800 rounded"
                ):
                    with ui.column().classes("w-full gap-2 p-2"):
                        for s in defeated:
                            _render_slot_card(s, acted_section=True)

    with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-2 gap-4 items-start"):
        _render_side_column(
            title="Heroes Side",
            icon="shield",
            side_key="heroes",
            slots=hero_slots,
            accent_border="border-emerald-500/80",
            header_color="text-emerald-300",
        )
        with ui.column().classes("w-full gap-3"):
            _render_side_column(
                title="Director Side",
                icon="whatshot",
                side_key="director",
                slots=director_slots,
                accent_border="border-rose-500/80",
                header_color="text-rose-300",
            )
            if terrain_list:
                with ui.card().classes("w-full p-3.5 gap-2 bg-[#151522] border border-amber-900/60"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("terrain", size="sm").classes("text-amber-400")
                        ui.label(f"Dynamic Terrain ({len(terrain_list)})").classes("text-sm font-bold text-amber-300")
                    for t_obj in terrain_list:
                        _render_member_row(t_obj, has_captain=False)

    ui.label(DRAW_STEEL_CREATOR_LICENSE_FOOTER).classes(
        "w-full text-center text-[11px] text-slate-500 pt-4 pb-2"
    )
