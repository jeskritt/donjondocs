"""
AI Helper Docstring
Purpose: Dedicated Play Mode UI for Daggerheart encounters (`render_daggerheart_play_view`). Implements Daggerheart's initiative-free Spotlight & GM Fear Pool (0-12) play loop with a sticky Fear & Spotlight header, GM Fear Spend & Rules Reference drawer, interactive Standard/Loop/Dynamic (Progress & Consequence) Countdowns and Hope & Fear Shared Pools, pinned Scene Environment cards with 1-click Fear feature buttons, optional SRD p.36 Action Tokens tracker, and a two-column Heroes vs. Adversaries board supporting upward HP/Stress pips, Minion (X) overflow squads, Horde half-HP reduced-damage alerts, Relentless (X) multi-spotlight counters, Slow prep tokens, and Hope & Fear Evolution toggles.
Interactions:
- `app.services.combat_engine`: pure Daggerheart play mutations (`adjust_daggerheart_fear`, `set_daggerheart_fear`, `spotlight_daggerheart_combatant`, `return_spotlight_to_pcs`, `apply_daggerheart_damage`, `adjust_daggerheart_stress`, `is_daggerheart_horde_half`, `tick_daggerheart_countdown`, `adjust_daggerheart_shared_pool`, `spend_daggerheart_fear_feature`).
- `app.ui.components.combat.quick_modals`: `open_daggerheart_damage_dialog`, `open_quick_conditions_dialog`, `open_stat_block_dialog`, `open_combatant_editor_dialog`.
- Dispatched from `app.ui.components.combat.play_view.render_play_view`.
"""

from __future__ import annotations

import uuid
from typing import Awaitable, Callable

from nicegui import ui

from app.schemas.card_systems import DAGGERHEART_DPCGL_FOOTER
from app.schemas.combat import (
    CombatEncounterState,
    Combatant,
    DaggerheartCountdown,
    DaggerheartSharedPool,
)
from app.services.combat_engine import (
    adjust_daggerheart_fear,
    adjust_daggerheart_shared_pool,
    adjust_daggerheart_stress,
    apply_daggerheart_damage,
    is_daggerheart_horde_half,
    return_spotlight_to_pcs,
    set_daggerheart_fear,
    spend_daggerheart_fear_feature,
    spotlight_daggerheart_combatant,
    tick_daggerheart_countdown,
)
from app.ui.components.combat.quick_modals import (
    open_combatant_editor_dialog,
    open_daggerheart_damage_dialog,
    open_quick_conditions_dialog,
    open_stat_block_dialog,
)
from app.ui.components.combat.setup_view import render_source_link
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]

_ADV_TYPE_BADGE_COLORS: dict[str, str] = {
    "solo": "red-10",
    "bruiser": "deep-orange-9",
    "leader": "purple-9",
    "horde": "amber-9",
    "minion": "blue-grey-8",
    "ranged": "cyan-9",
    "skulk": "indigo-9",
    "standard": "blue-9",
    "social": "pink-9",
    "support": "teal-9",
    "environment": "teal-8",
    "hero": "green-9",
}

_COUNTDOWN_KIND_META: dict[str, tuple[str, str]] = {
    "standard": ("Standard", "blue-grey-8"),
    "loop": ("Loop", "cyan-9"),
    "progress": ("Dynamic Progress", "green-9"),
    "consequence": ("Dynamic Consequence", "red-9"),
}

_SCENE_FEAR_GUIDE: tuple[tuple[str, str, str], ...] = (
    ("Incidental", "0–1 Fear", "Brief hazard, minor obstacle, or quick flavor beat."),
    ("Minor", "1–3 Fear", "Quick skirmish, tense social beat, or exploration hurdle."),
    ("Standard", "2–4 Fear", "Core combat encounter or major dramatic set piece."),
    ("Major", "4–8 Fear", "High-stakes battle, mini-boss, or multi-stage hazard."),
    ("Climactic", "6–12 Fear", "Arc finale, Solo boss showdown, or world-shaking crisis."),
)


def _replace_combatant(state: CombatEncounterState, updated: Combatant) -> CombatEncounterState:
    out = state.model_copy(deep=True)
    out.combatants = [updated if c.id == updated.id else c for c in out.combatants]
    return out


def render_daggerheart_play_view(
    *,
    encounter_id: str,
    system_style: str,
    user,
    ui_state: dict,
    get_state: Callable[[], CombatEncounterState],
    save_state: SaveStateFn,
    on_switch_to_setup: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Render Daggerheart's initiative-free Spotlight, GM Fear Pool, Environment & Countdown Play Mode."""
    state = get_state()
    dh_enc = state.daggerheart

    visible_combatants = [c for c in state.combatants if c.visible]
    hidden_combatants = [c for c in state.combatants if not c.visible]

    environments = [c for c in visible_combatants if c.dh.adv_type == "environment"]
    heroes = [
        c for c in visible_combatants
        if c.dh.adv_type != "environment" and (c.disposition == "friendly" or c.dh.adv_type == "hero")
    ]
    adversaries = [
        c for c in visible_combatants
        if c.dh.adv_type != "environment" and not (c.disposition == "friendly" or c.dh.adv_type == "hero")
    ]

    spotlight_target = next(
        (c for c in visible_combatants if c.id == dh_enc.spotlight_combatant_id),
        None,
    )

    async def _adj_fear(delta: int) -> None:
        updated, msg = adjust_daggerheart_fear(get_state(), delta)
        await save_state(updated)
        if msg:
            ui.notify(msg, type="info", position="top", timeout=2800)

    async def _set_fear(val: int) -> None:
        live = get_state()
        target_val = 0 if live.daggerheart.fear == val and val == 1 else val
        await save_state(set_daggerheart_fear(live, target_val))

    async def _spotlight(cid: str, *, spend_fear: bool = False) -> None:
        updated, msg = spotlight_daggerheart_combatant(get_state(), cid, spend_fear=spend_fear)
        await save_state(updated)
        if msg:
            is_warn = "Not enough Fear" in msg or "cap reached" in msg or "already acted" in msg
            ui.notify(msg, type="warning" if is_warn else "info", position="top", timeout=4000)

    async def _return_to_pcs() -> None:
        updated, msg = return_spotlight_to_pcs(get_state())
        await save_state(updated)
        notify_success(msg)

    async def _toggle_action_tokens(val: bool) -> None:
        live = get_state().model_copy(deep=True)
        live.daggerheart.use_action_tokens = bool(val)
        await save_state(live)

    async def _spend_fear_feat(src_name: str, feat_name: str, cost: int) -> None:
        updated, msg = spend_daggerheart_fear_feature(get_state(), src_name, feat_name, cost)
        if "Need " in msg:
            notify_error(msg)
            return
        await save_state(updated)
        notify_success(msg)

    async def _toggle_hp_pip(cid: str, pip_idx: int) -> None:
        live = get_state()
        c = next((x for x in live.combatants if x.id == cid), None)
        if c is None:
            return
        if c.dh.adv_type == "minion":
            # Minion pips represent ALIVE minions (clicking pip k sets alive to k, or k-1 if clicking top alive pip)
            new_alive = pip_idx - 1 if c.dh.minion_alive == pip_idx else pip_idx
            delta = c.dh.minion_alive - new_alive
            updated_c, msg = apply_daggerheart_damage(c, direct_hp_marks=delta)
            await save_state(_replace_combatant(live, updated_c))
            if "WIPED" in msg:
                ui.notify(msg, type="warning", position="top", timeout=3500)
            return
        # Upward HP marking: clicking pip k sets hp_marked = k (or k-1 if clicking the top marked pip)
        target_marked = pip_idx - 1 if c.dh.hp_marked == pip_idx else pip_idx
        delta = target_marked - c.dh.hp_marked
        updated_c, msg = apply_daggerheart_damage(c, direct_hp_marks=delta)
        await save_state(_replace_combatant(live, updated_c))
        if "DEFEATED" in msg or "Horde at half HP" in msg:
            ui.notify(msg, type="warning", position="top", timeout=4500)

    async def _toggle_stress_pip(cid: str, pip_idx: int) -> None:
        live = get_state()
        c = next((x for x in live.combatants if x.id == cid), None)
        if c is None:
            return
        target_s = pip_idx - 1 if c.dh.stress_marked == pip_idx else pip_idx
        delta = target_s - c.dh.stress_marked
        updated_c, msg = adjust_daggerheart_stress(c, delta)
        await save_state(_replace_combatant(live, updated_c))
        if "VULNERABLE" in msg or "overflow" in msg:
            ui.notify(msg, type="warning", position="top", timeout=4500)

    async def _toggle_hero_hope(cid: str, pip_idx: int) -> None:
        live = get_state()
        c = next((x for x in live.combatants if x.id == cid), None)
        if c is None:
            return
        new_hope = pip_idx - 1 if c.dh.hope_current == pip_idx else pip_idx
        updated_c = c.model_copy(deep=True)
        updated_c.dh.hope_current = max(0, min(updated_c.dh.hope_max, new_hope))
        await save_state(_replace_combatant(live, updated_c))

    async def _toggle_hero_armor(cid: str, pip_idx: int) -> None:
        live = get_state()
        c = next((x for x in live.combatants if x.id == cid), None)
        if c is None:
            return
        new_m = pip_idx - 1 if c.dh.armor_slots_marked == pip_idx else pip_idx
        updated_c = c.model_copy(deep=True)
        updated_c.dh.armor_slots_marked = max(0, min(updated_c.dh.armor_score, new_m))
        await save_state(_replace_combatant(live, updated_c))

    async def _toggle_slow_prep(cid: str) -> None:
        live = get_state()
        c = next((x for x in live.combatants if x.id == cid), None)
        if c is None:
            return
        updated_c = c.model_copy(deep=True)
        updated_c.dh.slow_prepped = not updated_c.dh.slow_prepped
        await save_state(_replace_combatant(live, updated_c))

    async def _toggle_evolution(cid: str) -> None:
        live = get_state()
        c = next((x for x in live.combatants if x.id == cid), None)
        if c is None:
            return
        updated_c = c.model_copy(deep=True)
        updated_c.dh.evolved = not updated_c.dh.evolved
        await save_state(_replace_combatant(live, updated_c))
        if updated_c.dh.evolved:
            notify_success(f"{c.name} EVOLVED!")

    async def _ensure_shared_pool(pool_name: str) -> None:
        live = get_state().model_copy(deep=True)
        if any(p.name.lower() == pool_name.lower() for p in live.daggerheart.shared_pools):
            notify_success(f"{pool_name} is already tracked above.")
            return
        live.daggerheart.shared_pools.append(DaggerheartSharedPool(id=str(uuid.uuid4()), name=pool_name, tokens=1))
        await save_state(live)
        notify_success(f"Added Shared Pool: {pool_name}")

    async def _reset_scene() -> None:
        live = get_state().model_copy(deep=True)
        live.daggerheart.spotlight_holder = "pcs"
        live.daggerheart.spotlight_combatant_id = None
        for c in live.combatants:
            c.dh.spotlights_this_turn = 0
            c.dh.slow_prepped = False
            c.dh.action_tokens = 0
            if c.disposition != "friendly" and c.dh.adv_type != "hero":
                c.dh.hp_marked = 0
                c.dh.stress_marked = 0
                c.dh.evolved = False
                if c.dh.adv_type == "minion":
                    c.dh.minion_alive = c.dh.minion_count
                    c.hp_current = c.dh.minion_count
                else:
                    c.hp_current = c.hp_max
        for cd in live.daggerheart.countdowns:
            cd.current_value = cd.starting_value
            cd.triggered_count = 0
        for p in live.daggerheart.shared_pools:
            p.tokens = 0
        await save_state(live)
        notify_success("Scene reset (Fear Pool preserved across scenes per SRD p.34).")

    def _open_add_countdown_dialog() -> None:
        dlg = ui.dialog()
        with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
            ui.label("Add Daggerheart Countdown").classes("text-lg font-bold text-white")
            name_in = ui.input("Countdown Name", placeholder="e.g. Ritual Completion, Collapsing Bridge…").props(
                "dense outlined autofocus"
            ).classes("w-full mt-2")
            with ui.row().classes("w-full gap-2 mt-2"):
                kind_in = ui.select(
                    options={
                        "standard": "Standard (tick -1)",
                        "loop": "Loop (resets at 0)",
                        "progress": "Dynamic Progress (PC successes)",
                        "consequence": "Dynamic Consequence (Fear / Failures)",
                    },
                    value="standard",
                    label="Type",
                ).props("dense outlined options-dense").classes("flex-1")
                val_in = ui.number("Start Value", value=4, min=1, max=30, step=1).props("dense outlined").classes("w-28")
            note_in = ui.input("Trigger / Effect Note", placeholder="What happens at 0?").props("dense outlined").classes("w-full mt-2")

            async def _create():
                nm = (name_in.value or "").strip()
                if not nm:
                    notify_error("Enter a countdown name.")
                    return
                sv = max(1, min(30, int(val_in.value or 4)))
                live = get_state().model_copy(deep=True)
                live.daggerheart.countdowns.append(
                    DaggerheartCountdown(
                        id=str(uuid.uuid4()),
                        name=nm[:80],
                        kind=kind_in.value or "standard",  # type: ignore[arg-type]
                        starting_value=sv,
                        current_value=sv,
                        note=(note_in.value or "").strip()[:240],
                    )
                )
                await save_state(live)
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Add Countdown", icon="timer", on_click=_create).props("unelevated color=deep-purple-8")
        dlg.open()

    def _open_add_pool_dialog() -> None:
        dlg = ui.dialog()
        with dlg, ui.card().classes("w-full max-w-sm").style(DIALOG_CARD_STYLE):
            ui.label("Add Shared Token Pool").classes("text-lg font-bold text-white")
            name_in = ui.input("Pool Name", placeholder="e.g. Mechanorb Pool, Guahalan Pool…").props(
                "dense outlined autofocus"
            ).classes("w-full mt-2")
            note_in = ui.input("Rule Note (optional)", placeholder="How tokens are added/spent…").props(
                "dense outlined"
            ).classes("w-full mt-2")

            async def _create():
                nm = (name_in.value or "").strip()
                if not nm:
                    notify_error("Enter a pool name.")
                    return
                live = get_state().model_copy(deep=True)
                live.daggerheart.shared_pools.append(
                    DaggerheartSharedPool(
                        id=str(uuid.uuid4()),
                        name=nm[:80],
                        tokens=0,
                        note=(note_in.value or "").strip()[:240],
                    )
                )
                await save_state(live)
                dlg.close()

            with ui.row().classes("w-full justify-end gap-2 mt-3"):
                ui.button("Cancel", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
                ui.button("Add Pool", icon="toll", on_click=_create).props("unelevated color=deep-purple-8")
        dlg.open()

    def _open_gm_fear_drawer() -> None:
        dlg = ui.dialog()
        with dlg, ui.card().classes("w-full max-w-2xl max-h-[88vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
            live_now = get_state()
            with ui.row().classes("w-full items-center justify-between"):
                with ui.row().classes("items-center gap-2"):
                    ui.icon("whatshot", color="purple-4").classes("text-2xl")
                    ui.label("GM Fear Spend & Daggerheart Reference").classes("text-lg font-bold text-white")
                ui.badge(f"Fear: {live_now.daggerheart.fear} / 12", color="deep-purple-8").classes("font-mono text-sm px-2 py-1")

            # 1. Universal Fear Spends
            ui.label("Universal GM Fear Spends (SRD p.34)").classes("text-xs font-bold uppercase tracking-wider text-purple-300 mt-3")
            with ui.column().classes("w-full gap-1.5 mt-1"):
                for label_txt, desc_txt, cost_val in (
                    ("Spotlight Additional Adversary", "After an adversary acts, spend 1 Fear to spotlight another adversary immediately.", 1),
                    ("Interrupt the Players", "Spend 1 Fear to seize the Spotlight from the PCs between actions.", 1),
                    ("Add Adversary Experience (+2)", "Spend 1 Fear to add a relevant Experience bonus to an adversary's roll.", 1),
                ):
                    with ui.row().classes("w-full items-center justify-between gap-2 px-3 py-2 rounded bg-slate-900/80 border border-slate-700/70"):
                        with ui.column().classes("gap-0 flex-1 min-w-0"):
                            ui.label(label_txt).classes("text-xs font-semibold text-white")
                            ui.label(desc_txt).classes("text-[11px] text-slate-400")
                        ui.button(
                            f"Spend {cost_val} Fear",
                            on_click=lambda _e, ln=label_txt, cv=cost_val: _spend_and_close(dlg, "GM Move", ln, cv),
                        ).props("unelevated dense no-caps color=deep-purple-8").classes("text-xs px-2")

            # 2. Active Scene Environment & Adversary Fear Features
            scene_feats: list[tuple[str, dict]] = []
            for ent in environments + adversaries:
                for ff in ent.dh.fear_features or []:
                    scene_feats.append((ent.name, ff))

            if scene_feats:
                ui.label("Active Scene Fear Features").classes("text-xs font-bold uppercase tracking-wider text-teal-300 mt-4")
                with ui.column().classes("w-full gap-1.5 mt-1"):
                    for src_nm, ff in scene_feats:
                        f_nm = str(ff.get("name") or "Feature")
                        f_cost = max(1, int(ff.get("cost") or 1))
                        f_var = bool(ff.get("variable_cost"))
                        f_txt = str(ff.get("text") or "")
                        with ui.row().classes("w-full items-start justify-between gap-2 px-3 py-2 rounded bg-slate-900/80 border border-teal-800/50"):
                            with ui.column().classes("gap-0.5 flex-1 min-w-0"):
                                ui.label(f"{src_nm} — {f_nm}").classes("text-xs font-semibold text-teal-200")
                                ui.label(f_txt).classes("text-[11px] text-slate-300")
                            cost_lbl = "Spend X Fear" if f_var else f"Spend {f_cost} Fear"
                            ui.button(
                                cost_lbl,
                                on_click=lambda _e, sn=src_nm, fn=f_nm, fc=f_cost: _spend_and_close(dlg, sn, fn, fc),
                            ).props("unelevated dense no-caps color=teal-9").classes("text-xs px-2 shrink-0")

            # 3. Scene Fear Spend Guide (SRD p.34)
            ui.label("Scene Fear Spend Guide").classes("text-xs font-bold uppercase tracking-wider text-amber-300 mt-4")
            with ui.column().classes("w-full gap-1 mt-1"):
                for tone, rng, hint in _SCENE_FEAR_GUIDE:
                    with ui.row().classes("w-full items-center gap-2 text-xs px-2 py-1 rounded bg-slate-900/60"):
                        ui.badge(rng, color="deep-purple-9").classes("font-mono text-[11px] w-20 justify-center")
                        ui.label(tone).classes("font-semibold text-white w-24")
                        ui.label(hint).classes("text-slate-400 flex-1")

            # 4. Dynamic Countdown Outcomes Reference (SRD p.35)
            ui.label("Dynamic Countdown Ticks by Duality Roll (SRD p.35)").classes("text-xs font-bold uppercase tracking-wider text-cyan-300 mt-4")
            with ui.element("div").classes("w-full grid grid-cols-3 gap-1 text-[11px] mt-1 bg-slate-900/70 p-2 rounded border border-slate-700/60"):
                ui.label("Roll Outcome").classes("font-bold text-slate-300")
                ui.label("Progress Tick").classes("font-bold text-emerald-300 text-center")
                ui.label("Consequence Tick").classes("font-bold text-rose-300 text-center")
                for o_lbl, p_val, c_val in (
                    ("Critical Success", "-3", "0"),
                    ("Success with Hope", "-2", "0"),
                    ("Success with Fear", "-1", "-1"),
                    ("Failure with Hope", "0", "-2"),
                    ("Failure with Fear", "0", "-3"),
                ):
                    ui.label(o_lbl).classes("text-slate-200")
                    ui.label(p_val).classes("font-mono text-emerald-300 text-center")
                    ui.label(c_val).classes("font-mono text-rose-300 text-center")

            with ui.row().classes("w-full justify-end mt-3"):
                ui.button("Close", on_click=dlg.close).props("unelevated color=primary")
        dlg.open()

    async def _spend_and_close(dlg, src_name: str, feat_name: str, cost: int) -> None:
        await _spend_fear_feat(src_name, feat_name, cost)
        dlg.close()

    # =========================================================================
    # 1. Sticky Spotlight & GM Fear Pool Bar
    # =========================================================================
    with ui.card().classes(
        "w-full bg-slate-900/95 border border-purple-700/60 p-3 sticky top-14 z-20 shadow-lg"
    ):
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-3"):
            # Left: Spotlight Indicator
            with ui.row().classes("items-center gap-2 flex-wrap"):
                is_pcs = dh_enc.spotlight_holder == "pcs"
                spot_bg = "bg-emerald-950/90 border-emerald-500/70" if is_pcs else "bg-purple-950/90 border-purple-500/70"
                with ui.row().classes(f"items-center gap-2 px-3 py-1.5 rounded-lg border {spot_bg}"):
                    ui.icon("flare" if is_pcs else "whatshot", color="emerald-4" if is_pcs else "purple-4").classes("text-lg")
                    with ui.column().classes("gap-0 leading-tight"):
                        ui.label("SPOTLIGHT").classes("text-[9px] font-bold tracking-widest text-slate-400")
                        holder_txt = (
                            f"HEROES — {spotlight_target.name}"
                            if (is_pcs and spotlight_target)
                            else ("HEROES" if is_pcs else (f"GM — {spotlight_target.name}" if spotlight_target else "GM / ADVERSARIES"))
                        )
                        ui.label(holder_txt).classes(
                            "text-sm font-bold " + ("text-emerald-200" if is_pcs else "text-purple-200")
                        )
                if not is_pcs:
                    ui.button(
                        "Return to Heroes",
                        icon="arrow_back",
                        on_click=_return_to_pcs,
                    ).props("unelevated dense no-caps color=green-9").classes("text-xs px-2.5")

            # Center: GM Fear Pool (0-12 clickable pips)
            with ui.row().classes("items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-950/85 border border-purple-800/70 flex-wrap"):
                ui.label("FEAR").classes("text-[11px] font-extrabold tracking-widest text-purple-300")
                ui.button(icon="remove", on_click=lambda: _adj_fear(-1), color=None).props("flat dense round size=xs").classes("text-purple-300")
                with ui.row().classes("items-center gap-1"):
                    for i in range(1, 13):
                        filled = i <= dh_enc.fear
                        btn_cls = (
                            "w-5 h-5 rounded-full text-[10px] font-bold flex items-center justify-center cursor-pointer transition-all "
                            + (
                                "bg-purple-600 text-white ring-1 ring-purple-300 shadow shadow-purple-500/50"
                                if filled
                                else "bg-slate-800 text-slate-500 border border-slate-700 hover:border-purple-500"
                            )
                        )
                        ui.html(f'<div title="Set Fear to {i}">{i}</div>').classes(btn_cls).on(
                            "click", lambda _e, idx=i: _set_fear(idx)
                        )
                ui.button(icon="add", on_click=lambda: _adj_fear(1), color=None).props("flat dense round size=xs").classes("text-purple-300")
                ui.badge(f"{dh_enc.fear} / 12", color="deep-purple-8").classes("font-mono text-xs font-bold px-2")

            # Right: Quick GM Tools
            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                ui.button(
                    "Fear Guide",
                    icon="menu_book",
                    on_click=_open_gm_fear_drawer,
                ).props("outline dense no-caps color=purple-3").classes("text-xs px-2")
                ui.button(
                    "Countdown",
                    icon="timer",
                    on_click=_open_add_countdown_dialog,
                ).props("outline dense no-caps color=cyan-3").classes("text-xs px-2")
                ui.switch(
                    "Action Tokens",
                    value=bool(dh_enc.use_action_tokens),
                    on_change=lambda e: _toggle_action_tokens(bool(e.value)),
                ).props("dense color=amber-7").classes("text-xs text-slate-300")
                ui.button(icon="restart_alt", on_click=_reset_scene, color=None).props("flat dense round size=sm").classes(
                    "text-slate-400 hover:text-amber-300"
                ).tooltip("Reset scene HP/Stress/Countdowns (preserves Fear Pool)")
                if on_switch_to_setup is not None:
                    ui.button("Setup", icon="tune", on_click=on_switch_to_setup, color=None).props(
                        "flat dense no-caps"
                    ).classes("text-slate-300 text-xs")

    # =========================================================================
    # 2. Active Countdowns & Hope & Fear Shared Pools Strip
    # =========================================================================
    suggested_pools = sorted(
        {
            c.dh.pool_name
            for c in adversaries
            if c.dh.pool_name and not any(p.name.lower() == c.dh.pool_name.lower() for p in dh_enc.shared_pools)
        }
    )

    if dh_enc.countdowns or dh_enc.shared_pools or suggested_pools:
        with ui.row().classes("w-full gap-2 flex-wrap mt-2 items-stretch"):
            for cd in dh_enc.countdowns:
                k_lbl, k_col = _COUNTDOWN_KIND_META.get(cd.kind, ("Standard", "blue-grey-8"))
                is_zero = cd.current_value == 0
                border_cls = "border-amber-500/80 bg-amber-950/30" if is_zero else "border-cyan-800/70 bg-slate-900/90"
                with ui.card().classes(f"p-2.5 border {border_cls} min-w-[240px] flex-1 max-w-sm"):
                    with ui.row().classes("w-full items-center justify-between gap-2"):
                        with ui.row().classes("items-center gap-1.5 min-w-0"):
                            ui.label(cd.name).classes("text-xs font-bold text-white truncate")
                            ui.badge(k_lbl, color=k_col).classes("text-[10px]")
                            if cd.triggered_count > 0:
                                ui.badge(f"×{cd.triggered_count}", color="amber-9").classes("text-[10px] font-mono")
                        with ui.row().classes("items-center gap-0.5"):
                            async def _cd_tick(cid=cd.id, d=-1):
                                upd, msg = tick_daggerheart_countdown(get_state(), cid, delta=d)
                                await save_state(upd)
                                if "TRIGGERED" in msg:
                                    ui.notify(msg, type="warning", position="top", timeout=5000)

                            async def _cd_reset(cid=cd.id):
                                live = get_state().model_copy(deep=True)
                                for x in live.daggerheart.countdowns:
                                    if x.id == cid:
                                        x.current_value = x.starting_value
                                await save_state(live)

                            async def _cd_del(cid=cd.id):
                                live = get_state().model_copy(deep=True)
                                live.daggerheart.countdowns = [x for x in live.daggerheart.countdowns if x.id != cid]
                                await save_state(live)

                            ui.button(icon="remove", on_click=lambda _e, cid=cd.id: _cd_tick(cid, -1), color=None).props("flat dense round size=xs").classes("text-rose-300")
                            ui.label(f"{cd.current_value}/{cd.starting_value}").classes("font-mono text-sm font-extrabold text-cyan-200 px-1")
                            ui.button(icon="add", on_click=lambda _e, cid=cd.id: _cd_tick(cid, 1), color=None).props("flat dense round size=xs").classes("text-emerald-300")
                            ui.button(icon="refresh", on_click=lambda _e, cid=cd.id: _cd_reset(cid), color=None).props("flat dense round size=xs").classes("text-slate-400").tooltip("Reset")
                            ui.button(icon="close", on_click=lambda _e, cid=cd.id: _cd_del(cid), color=None).props("flat dense round size=xs").classes("text-slate-500").tooltip("Remove")
                    if cd.note:
                        ui.label(cd.note).classes("text-[11px] text-slate-400 mt-0.5")
                    if cd.kind in ("progress", "consequence"):
                        with ui.row().classes("w-full gap-1 mt-1.5 flex-wrap"):
                            outcomes = (
                                [("Crit (-3)", "crit", "green-9"), ("Suc+H (-2)", "success_hope", "teal-9"), ("Suc+F (-1)", "success_fear", "amber-9")]
                                if cd.kind == "progress"
                                else [("Suc+F (-1)", "success_fear", "amber-9"), ("Fail+H (-2)", "failure_hope", "orange-9"), ("Fail+F (-3)", "failure_fear", "red-9")]
                            )
                            for o_lbl, o_key, o_col in outcomes:
                                async def _dyn(cid=cd.id, ok=o_key):
                                    upd, msg = tick_daggerheart_countdown(get_state(), cid, duality_outcome=ok)  # type: ignore[arg-type]
                                    await save_state(upd)
                                    if "TRIGGERED" in msg:
                                        ui.notify(msg, type="warning", position="top", timeout=5000)

                                ui.button(o_lbl, on_click=_dyn).props(f"unelevated dense no-caps color={o_col}").classes("text-[10px] px-1.5 py-0")

            for pool in dh_enc.shared_pools:
                with ui.card().classes("p-2.5 border border-purple-700/70 bg-slate-900/90 min-w-[200px]"):
                    with ui.row().classes("w-full items-center justify-between gap-2"):
                        with ui.row().classes("items-center gap-1.5"):
                            ui.icon("toll", color="purple-3").classes("text-sm")
                            ui.label(pool.name).classes("text-xs font-bold text-purple-200")
                        with ui.row().classes("items-center gap-0.5"):
                            ui.button(
                                icon="remove",
                                on_click=lambda _e, pid=pool.id: save_state(adjust_daggerheart_shared_pool(get_state(), pid, -1)),
                                color=None,
                            ).props("flat dense round size=xs").classes("text-rose-300")
                            ui.badge(str(pool.tokens), color="deep-purple-8").classes("font-mono text-xs font-bold px-2")
                            ui.button(
                                icon="add",
                                on_click=lambda _e, pid=pool.id: save_state(adjust_daggerheart_shared_pool(get_state(), pid, 1)),
                                color=None,
                            ).props("flat dense round size=xs").classes("text-emerald-300")
                            ui.button(
                                icon="delete_sweep",
                                on_click=lambda _e, pid=pool.id, t=pool.tokens: save_state(adjust_daggerheart_shared_pool(get_state(), pid, -t)),
                                color=None,
                            ).props("flat dense round size=xs").classes("text-amber-300").tooltip("Clear tokens")

                            async def _del_pool(pid=pool.id):
                                live = get_state().model_copy(deep=True)
                                live.daggerheart.shared_pools = [x for x in live.daggerheart.shared_pools if x.id != pid]
                                await save_state(live)

                            ui.button(icon="close", on_click=_del_pool, color=None).props("flat dense round size=xs").classes("text-slate-500")
                    if pool.note:
                        ui.label(pool.note).classes("text-[11px] text-slate-400 mt-0.5")

            for sp_name in suggested_pools:
                ui.button(
                    f"+ Track {sp_name}",
                    icon="toll",
                    on_click=lambda _e, pn=sp_name: _ensure_shared_pool(pn),
                ).props("outline dense no-caps color=purple-3").classes("text-xs self-center")

    # =========================================================================
    # 3. Pinned Active Scene Environment Card(s)
    # =========================================================================
    for env in environments:
        diff_txt = env.dh.difficulty_label or str(env.dh.difficulty or "11")
        with ui.card().classes("w-full mt-2 p-3 bg-teal-950/35 border border-teal-600/60"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    ui.icon("landscape", color="teal-3").classes("text-xl")
                    ui.label(env.name).classes("text-sm font-bold text-teal-100")
                    ui.badge(f"Tier {env.dh.tier} {env.dh.env_type or 'Environment'}", color="teal-9").classes("text-[11px]")
                    ui.badge(f"Diff {diff_txt}", color="cyan-9").classes("text-[11px] font-mono")
                    if env.dh.impulses:
                        ui.label(f"Impulses: {env.dh.impulses}").classes("text-xs text-teal-200/80 italic")
                with ui.row().classes("items-center gap-1"):
                    if env.stat_block_md:
                        ui.button(
                            "Stat Block",
                            icon="article",
                            on_click=lambda _e, c=env: open_stat_block_dialog(c, encounter_id, system_style, user),
                            color=None,
                        ).props("flat dense no-caps").classes("text-teal-200 text-xs")
                    ui.button(
                        icon="edit",
                        on_click=lambda _e, cid=env.id: open_combatant_editor_dialog(get_state, system_style, save_state, editing_id=cid),
                        color=None,
                    ).props("flat dense round size=xs").classes("text-slate-400")
            if env.dh.fear_features:
                with ui.row().classes("w-full gap-2 flex-wrap mt-2"):
                    for ff in env.dh.fear_features:
                        f_nm = str(ff.get("name") or "Feature")
                        f_cost = max(1, int(ff.get("cost") or 1))
                        f_var = bool(ff.get("variable_cost"))
                        f_txt = str(ff.get("text") or "")
                        lbl = f"Spend {'X' if f_var else f_cost} Fear: {f_nm}"
                        ui.button(
                            lbl,
                            icon="whatshot",
                            on_click=lambda _e, en=env.name, fn=f_nm, fc=f_cost: _spend_fear_feat(en, fn, fc),
                        ).props("unelevated dense no-caps color=deep-purple-8").classes("text-xs px-2.5").tooltip(f_txt)

    # =========================================================================
    # 4. Empty State
    # =========================================================================
    if not heroes and not adversaries and not environments:
        with ui.card().classes("w-full mt-3 p-6 bg-slate-900/70 border border-slate-700/70 items-center text-center"):
            ui.label("No visible Heroes or Adversaries in this scene yet.").classes("text-sm text-slate-300")
            if on_switch_to_setup is not None:
                ui.button("Add Combatants in Setup", icon="tune", on_click=on_switch_to_setup).props(
                    "unelevated color=primary"
                ).classes("mt-2")

    # =========================================================================
    # 5. Two-Column Spotlight Board: Heroes (Left) vs Adversaries (Right)
    # =========================================================================
    if heroes or adversaries:
        with ui.element("div").classes("w-full grid grid-cols-1 lg:grid-cols-2 gap-4 mt-3 items-start"):
            # --- LEFT COLUMN: HEROES ---
            with ui.column().classes("w-full gap-2.5"):
                with ui.row().classes("w-full items-center justify-between px-1"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("shield", color="emerald-4").classes("text-lg")
                        ui.label(f"Heroes ({len(heroes)})").classes("text-sm font-bold uppercase tracking-wider text-emerald-300")
                    if dh_enc.use_action_tokens:
                        async def _reset_tokens():
                            live = get_state().model_copy(deep=True)
                            for c in live.combatants:
                                c.dh.action_tokens = 0
                            await save_state(live)
                            notify_success("Action Tokens reset for all Heroes.")

                        ui.button("Reset Tokens", on_click=_reset_tokens, color=None).props("flat dense no-caps").classes(
                            "text-amber-300 text-xs"
                        )

                if not heroes:
                    ui.label("No Heroes added — import Daggerheart PCs from Setup Mode.").classes(
                        "text-xs text-slate-500 italic px-2 py-4"
                    )

                for hero in heroes:
                    is_spot = dh_enc.spotlight_combatant_id == hero.id and dh_enc.spotlight_holder == "pcs"
                    down = hero.hp_max > 0 and hero.dh.hp_marked >= hero.hp_max
                    stress_full = hero.dh.stress_max > 0 and hero.dh.stress_marked >= hero.dh.stress_max
                    card_border = (
                        "border-emerald-400 ring-2 ring-emerald-500/40 bg-emerald-950/25"
                        if is_spot
                        else ("border-red-800/80 bg-slate-900/70 opacity-85" if down else "border-slate-700/80 bg-slate-900/90")
                    )
                    with ui.card().classes(f"w-full p-3 border {card_border} transition-all"):
                        with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                            with ui.row().classes("items-center gap-1.5 flex-wrap min-w-0"):
                                ui.label(hero.name).classes("text-sm font-bold text-white")
                                if hero.level:
                                    ui.badge(f"Lv {hero.level} · T{hero.dh.tier}", color="green-9").classes("text-[10px] font-mono")
                                ui.badge(f"Ev {hero.dh.difficulty or hero.ac}", color="cyan-9").classes("text-[10px] font-mono")
                                if hero.dh.major_threshold is not None and hero.dh.severe_threshold is not None:
                                    ui.badge(
                                        f"Thresh {hero.dh.major_threshold}/{hero.dh.severe_threshold}",
                                        color="blue-grey-8",
                                    ).classes("text-[10px] font-mono")
                                if down:
                                    ui.badge("DEATH MOVE!", color="red-10").classes("text-[10px] font-bold")
                                elif stress_full:
                                    ui.badge("VULNERABLE", color="amber-9").classes("text-[10px] font-bold")
                                render_source_link(hero, encounter_id, system_style, user)
                            with ui.row().classes("items-center gap-1"):
                                ui.button(
                                    "Spotlight",
                                    icon="flare",
                                    on_click=lambda _e, cid=hero.id: _spotlight(cid, spend_fear=False),
                                ).props(
                                    f"{'unelevated' if is_spot else 'outline'} dense no-caps color=green-8"
                                ).classes("text-xs px-2")

                        # Upward-marked HP, Stress, Armor & Hope pips
                        with ui.column().classes("w-full gap-1.5 mt-2"):
                            # HP Row
                            with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                                ui.label(f"HP {hero.dh.hp_marked}/{hero.hp_max}").classes("text-[11px] font-mono text-rose-300 w-16")
                                with ui.row().classes("items-center gap-1 flex-wrap"):
                                    for p in range(1, max(1, hero.hp_max) + 1):
                                        marked = p <= hero.dh.hp_marked
                                        cls = (
                                            "w-4 h-4 rounded-sm cursor-pointer border transition-all "
                                            + ("bg-rose-600 border-rose-300" if marked else "bg-slate-800 border-slate-600 hover:border-rose-400")
                                        )
                                        ui.element("div").classes(cls).on("click", lambda _e, cid=hero.id, idx=p: _toggle_hp_pip(cid, idx))
                            # Stress Row
                            with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                                ui.label(f"Stress {hero.dh.stress_marked}/{hero.dh.stress_max}").classes("text-[11px] font-mono text-amber-300 w-16")
                                with ui.row().classes("items-center gap-1 flex-wrap"):
                                    for p in range(1, max(1, hero.dh.stress_max) + 1):
                                        marked = p <= hero.dh.stress_marked
                                        cls = (
                                            "w-4 h-4 rounded-sm cursor-pointer border transition-all "
                                            + ("bg-amber-500 border-amber-200" if marked else "bg-slate-800 border-slate-600 hover:border-amber-400")
                                        )
                                        ui.element("div").classes(cls).on("click", lambda _e, cid=hero.id, idx=p: _toggle_stress_pip(cid, idx))
                            # Hope & Armor Row
                            with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                                with ui.row().classes("items-center gap-1.5"):
                                    ui.label(f"Hope {hero.dh.hope_current}/{hero.dh.hope_max}").classes("text-[11px] font-mono text-yellow-300")
                                    for p in range(1, max(1, hero.dh.hope_max) + 1):
                                        filled = p <= hero.dh.hope_current
                                        cls = (
                                            "w-3.5 h-3.5 rounded-full cursor-pointer border "
                                            + ("bg-yellow-400 border-yellow-200" if filled else "bg-slate-800 border-slate-600")
                                        )
                                        ui.element("div").classes(cls).on("click", lambda _e, cid=hero.id, idx=p: _toggle_hero_hope(cid, idx))
                                if hero.dh.armor_score > 0:
                                    with ui.row().classes("items-center gap-1"):
                                        ui.label(f"Armor {hero.dh.armor_slots_marked}/{hero.dh.armor_score}").classes("text-[11px] font-mono text-sky-300")
                                        for p in range(1, hero.dh.armor_score + 1):
                                            marked = p <= hero.dh.armor_slots_marked
                                            cls = (
                                                "w-3.5 h-3.5 rounded-sm cursor-pointer border "
                                                + ("bg-sky-500 border-sky-200" if marked else "bg-slate-800 border-slate-600")
                                            )
                                            ui.element("div").classes(cls).on("click", lambda _e, cid=hero.id, idx=p: _toggle_hero_armor(cid, idx))
                                if dh_enc.use_action_tokens:
                                    with ui.row().classes("items-center gap-1"):
                                        ui.label("Tokens:").classes("text-[11px] text-amber-200")
                                        for t in range(1, 4):
                                            spent = t <= hero.dh.action_tokens
                                            cls = (
                                                "w-3.5 h-3.5 rounded-full border "
                                                + ("bg-amber-400 border-amber-200" if spent else "bg-slate-800 border-amber-600/60")
                                            )
                                            ui.element("div").classes(cls)

                        # Conditions & Quick Actions
                        with ui.row().classes("w-full items-center justify-between flex-wrap gap-1.5 mt-2 pt-1.5 border-t border-slate-800"):
                            with ui.row().classes("items-center gap-1 flex-wrap"):
                                for cd in hero.conditions:
                                    ui.badge(cd.name, color="amber-9").classes("text-[10px]")
                            with ui.row().classes("items-center gap-1"):
                                ui.button(
                                    "Damage",
                                    icon="bolt",
                                    on_click=lambda _e, cid=hero.id: open_daggerheart_damage_dialog(get_state, cid, save_state),
                                ).props("flat dense no-caps color=red-4").classes("text-xs")
                                ui.button(
                                    "Conds",
                                    icon="warning_amber",
                                    on_click=lambda _e, cid=hero.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                                ).props("flat dense no-caps color=amber-4").classes("text-xs")
                                ui.button(
                                    icon="edit",
                                    on_click=lambda _e, cid=hero.id: open_combatant_editor_dialog(get_state, system_style, save_state, editing_id=cid),
                                    color=None,
                                ).props("flat dense round size=xs").classes("text-slate-400")

            # --- RIGHT COLUMN: ADVERSARIES ---
            with ui.column().classes("w-full gap-2.5"):
                with ui.row().classes("w-full items-center justify-between px-1"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("sports_martial_arts", color="purple-4").classes("text-lg")
                        ui.label(f"Adversaries ({len(adversaries)})").classes("text-sm font-bold uppercase tracking-wider text-purple-300")
                    ui.button("+ Shared Pool", icon="toll", on_click=_open_add_pool_dialog, color=None).props(
                        "flat dense no-caps"
                    ).classes("text-purple-300 text-xs")

                if not adversaries:
                    ui.label("No visible Adversaries — add Adversaries from the Daggerheart Library in Setup Mode.").classes(
                        "text-xs text-slate-500 italic px-2 py-4"
                    )

                for adv in adversaries:
                    is_spot = dh_enc.spotlight_combatant_id == adv.id and dh_enc.spotlight_holder == "gm"
                    is_minion = adv.dh.adv_type == "minion"
                    defeated = (adv.dh.minion_alive <= 0) if is_minion else (adv.hp_max > 0 and adv.dh.hp_marked >= adv.hp_max)
                    horde_half = is_daggerheart_horde_half(adv)
                    stress_full = adv.dh.stress_max > 0 and adv.dh.stress_marked >= adv.dh.stress_max
                    rel_max = max(1, int(adv.dh.relentless_max or 1))
                    type_col = _ADV_TYPE_BADGE_COLORS.get(adv.dh.adv_type, "indigo-9")

                    card_border = (
                        "border-purple-400 ring-2 ring-purple-500/40 bg-purple-950/30"
                        if is_spot
                        else ("border-slate-800 bg-slate-900/50 opacity-60" if defeated else "border-slate-700/80 bg-slate-900/90")
                    )
                    with ui.card().classes(f"w-full p-3 border {card_border} transition-all"):
                        # Header row
                        with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                            with ui.row().classes("items-center gap-1.5 flex-wrap min-w-0"):
                                ui.label(adv.name).classes(
                                    "text-sm font-bold " + ("line-through text-slate-400" if defeated else "text-white")
                                )
                                ui.badge(f"T{adv.dh.tier} {adv.dh.adv_type.title()}", color=type_col).classes("text-[10px]")
                                ui.badge(f"Diff {adv.dh.difficulty or adv.ac}", color="cyan-9").classes("text-[10px] font-mono")
                                if is_minion:
                                    ui.badge(f"Minion ({adv.dh.minion_threshold or 3})", color="blue-grey-8").classes("text-[10px] font-mono")
                                elif adv.dh.major_threshold is not None and adv.dh.severe_threshold is not None:
                                    ui.badge(f"Thresh {adv.dh.major_threshold}/{adv.dh.severe_threshold}", color="blue-grey-8").classes("text-[10px] font-mono")
                                else:
                                    ui.badge("Thresh None", color="blue-grey-8").classes("text-[10px] font-mono")
                                if defeated:
                                    ui.badge("DEFEATED", color="grey-9").classes("text-[10px] font-bold")
                                elif stress_full:
                                    ui.badge("VULNERABLE", color="amber-9").classes("text-[10px] font-bold")

                            with ui.row().classes("items-center gap-1"):
                                ui.button(
                                    "Spotlight",
                                    icon="whatshot",
                                    on_click=lambda _e, cid=adv.id: _spotlight(cid, spend_fear=False),
                                ).props(
                                    f"{'unelevated' if is_spot else 'outline'} dense no-caps color=purple-7"
                                ).classes("text-xs px-2")
                                ui.button(
                                    "-1 Fear",
                                    on_click=lambda _e, cid=adv.id: _spotlight(cid, spend_fear=True),
                                ).props("unelevated dense no-caps color=deep-purple-9").classes("text-[11px] px-2").tooltip(
                                    "Spend 1 Fear to spotlight this adversary additionally"
                                )

                        # Attack & Mechanics badges row
                        with ui.row().classes("w-full items-center gap-2 flex-wrap mt-1.5 text-xs"):
                            if adv.dh.weapon_name or adv.dh.weapon_damage:
                                eff_dmg = adv.dh.horde_reduced_damage if (horde_half and adv.dh.horde_reduced_damage) else adv.dh.weapon_damage
                                dmg_cls = "text-amber-300 font-bold" if horde_half else "text-slate-200 font-mono"
                                atk_summary = f"ATK {adv.dh.atk_mod or '+0'} • {adv.dh.weapon_name or 'Attack'} ({adv.dh.weapon_range or 'Melee'}) • {eff_dmg}"
                                ui.label(atk_summary).classes(f"text-[11px] {dmg_cls}")
                            if horde_half and adv.dh.horde_reduced_damage:
                                ui.badge(f"HALF HP → {adv.dh.horde_reduced_damage}", color="amber-9").classes("text-[10px] font-bold")
                            if rel_max > 1:
                                ui.badge(
                                    f"Relentless {adv.dh.spotlights_this_turn}/{rel_max}",
                                    color="deep-purple-8" if adv.dh.spotlights_this_turn < rel_max else "grey-9",
                                ).classes("text-[10px] font-mono")
                            if adv.dh.is_slow:
                                ui.button(
                                    "Slow: PREPPED ⚡" if adv.dh.slow_prepped else "Slow: Needs Prep",
                                    on_click=lambda _e, cid=adv.id: _toggle_slow_prep(cid),
                                ).props(
                                    f"{'unelevated' if adv.dh.slow_prepped else 'outline'} dense no-caps color=amber-8"
                                ).classes("text-[10px] px-1.5 py-0")
                            if adv.dh.has_evolution:
                                ui.button(
                                    "EVOLVED ⚡" if adv.dh.evolved else "Evolution Ready",
                                    on_click=lambda _e, cid=adv.id: _toggle_evolution(cid),
                                ).props(
                                    f"{'unelevated' if adv.dh.evolved else 'outline'} dense no-caps color=pink-9"
                                ).classes("text-[10px] px-1.5 py-0")
                            if adv.dh.pool_name:
                                ui.button(
                                    f"Pool: {adv.dh.pool_name}",
                                    on_click=lambda _e, pn=adv.dh.pool_name: _ensure_shared_pool(pn),
                                ).props("outline dense no-caps color=purple-3").classes("text-[10px] px-1.5 py-0")

                        # Upward-marked HP (or Minion Alive) & Stress Pips
                        with ui.column().classes("w-full gap-1.5 mt-2"):
                            if is_minion:
                                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                                    ui.label(f"Alive {adv.dh.minion_alive}/{adv.dh.minion_count}").classes("text-[11px] font-mono text-rose-300 w-20")
                                    with ui.row().classes("items-center gap-1 flex-wrap"):
                                        for p in range(1, max(1, adv.dh.minion_count) + 1):
                                            alive_pip = p <= adv.dh.minion_alive
                                            cls = (
                                                "w-4 h-4 rounded-full cursor-pointer border transition-all "
                                                + ("bg-rose-500 border-rose-200" if alive_pip else "bg-slate-800 border-slate-700 opacity-50")
                                            )
                                            ui.element("div").classes(cls).on("click", lambda _e, cid=adv.id, idx=p: _toggle_hp_pip(cid, idx))
                            else:
                                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                                    ui.label(f"HP {adv.dh.hp_marked}/{adv.hp_max}").classes("text-[11px] font-mono text-rose-300 w-16")
                                    with ui.row().classes("items-center gap-1 flex-wrap"):
                                        for p in range(1, max(1, adv.hp_max) + 1):
                                            marked = p <= adv.dh.hp_marked
                                            cls = (
                                                "w-4 h-4 rounded-sm cursor-pointer border transition-all "
                                                + ("bg-rose-600 border-rose-300" if marked else "bg-slate-800 border-slate-600 hover:border-rose-400")
                                            )
                                            ui.element("div").classes(cls).on("click", lambda _e, cid=adv.id, idx=p: _toggle_hp_pip(cid, idx))

                            if adv.dh.stress_max > 0:
                                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                                    ui.label(f"Stress {adv.dh.stress_marked}/{adv.dh.stress_max}").classes("text-[11px] font-mono text-amber-300 w-16")
                                    with ui.row().classes("items-center gap-1 flex-wrap"):
                                        for p in range(1, adv.dh.stress_max + 1):
                                            marked = p <= adv.dh.stress_marked
                                            cls = (
                                                "w-4 h-4 rounded-sm cursor-pointer border transition-all "
                                                + ("bg-amber-500 border-amber-200" if marked else "bg-slate-800 border-slate-600 hover:border-amber-400")
                                            )
                                            ui.element("div").classes(cls).on("click", lambda _e, cid=adv.id, idx=p: _toggle_stress_pip(cid, idx))

                        # Quick Fear-spend features directly on the Adversary card
                        if adv.dh.fear_features:
                            with ui.row().classes("w-full gap-1.5 flex-wrap mt-2"):
                                for ff in adv.dh.fear_features:
                                    f_nm = str(ff.get("name") or "Feature")
                                    f_cost = max(1, int(ff.get("cost") or 1))
                                    f_var = bool(ff.get("variable_cost"))
                                    f_txt = str(ff.get("text") or "")
                                    lbl = f"{'X' if f_var else f_cost} Fear: {f_nm}"
                                    ui.button(
                                        lbl,
                                        icon="whatshot",
                                        on_click=lambda _e, an=adv.name, fn=f_nm, fc=f_cost: _spend_fear_feat(an, fn, fc),
                                    ).props("outline dense no-caps color=purple-3").classes("text-[11px] px-2").tooltip(f_txt)

                        if adv.dh.motives:
                            ui.label(f"Motives: {adv.dh.motives}").classes("text-[11px] text-slate-400 italic mt-1.5")

                        # Conditions & Quick Actions
                        with ui.row().classes("w-full items-center justify-between flex-wrap gap-1.5 mt-2 pt-1.5 border-t border-slate-800"):
                            with ui.row().classes("items-center gap-1 flex-wrap"):
                                for cd in adv.conditions:
                                    ui.badge(cd.name, color="amber-9").classes("text-[10px]")
                            with ui.row().classes("items-center gap-1"):
                                ui.button(
                                    "Damage",
                                    icon="bolt",
                                    on_click=lambda _e, cid=adv.id: open_daggerheart_damage_dialog(get_state, cid, save_state),
                                ).props("flat dense no-caps color=red-4").classes("text-xs")
                                ui.button(
                                    "Conds",
                                    icon="warning_amber",
                                    on_click=lambda _e, cid=adv.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                                ).props("flat dense no-caps color=amber-4").classes("text-xs")
                                if adv.stat_block_md:
                                    ui.button(
                                        "Stat Block",
                                        icon="article",
                                        on_click=lambda _e, c=adv: open_stat_block_dialog(c, encounter_id, system_style, user),
                                        color=None,
                                    ).props("flat dense no-caps").classes("text-cyan-300 text-xs")
                                ui.button(
                                    icon="edit",
                                    on_click=lambda _e, cid=adv.id: open_combatant_editor_dialog(get_state, system_style, save_state, editing_id=cid),
                                    color=None,
                                ).props("flat dense round size=xs").classes("text-slate-400")

    # =========================================================================
    # 6. Hidden Waves Drawer
    # =========================================================================
    if hidden_combatants:
        with ui.expansion(
            f"Hidden Waves / Reserves ({len(hidden_combatants)})",
            icon="visibility_off",
        ).classes("w-full mt-3 bg-slate-900/80 border border-slate-700/70 rounded-lg text-slate-300"):
            with ui.column().classes("w-full gap-1.5 p-2"):
                async def _reveal_one(cid: str):
                    live = get_state().model_copy(deep=True)
                    for c in live.combatants:
                        if c.id == cid:
                            c.visible = True
                    await save_state(live)
                    notify_success("Revealed hidden wave combatant!")

                async def _reveal_all():
                    live = get_state().model_copy(deep=True)
                    for c in live.combatants:
                        c.visible = True
                    await save_state(live)
                    notify_success(f"Revealed all {len(hidden_combatants)} hidden combatants!")

                with ui.row().classes("w-full justify-end mb-1"):
                    ui.button("Reveal All", icon="visibility", on_click=_reveal_all).props(
                        "unelevated dense no-caps color=deep-purple-8"
                    ).classes("text-xs px-2.5")
                for hc in hidden_combatants:
                    with ui.row().classes("w-full items-center justify-between px-2 py-1 rounded bg-slate-950/60 border border-slate-800"):
                        with ui.row().classes("items-center gap-2"):
                            ui.label(hc.name).classes("text-xs font-semibold text-slate-200")
                            ui.badge(f"T{hc.dh.tier} {hc.dh.adv_type.title()}", color=_ADV_TYPE_BADGE_COLORS.get(hc.dh.adv_type, "indigo-9")).classes("text-[10px]")
                        ui.button("Reveal", icon="visibility", on_click=lambda _e, cid=hc.id: _reveal_one(cid)).props(
                            "outline dense no-caps color=purple-3"
                        ).classes("text-xs px-2")

    # =========================================================================
    # 7. Scoped DPCGL Attribution Footer
    # =========================================================================
    ui.label(DAGGERHEART_DPCGL_FOOTER).classes(
        "w-full text-center text-[11px] text-slate-500 mt-4 pt-2 border-t border-slate-800/80"
    )
