"""
AI Helper Docstring
Purpose: Dedicated narrative Play Mode UI for Shadowrun: Anarchy 2.0 encounters (`render_sra2_play_view`). Implements SRA2's GM-ordered Narration Queue (book pp. 65-68, zero dice-rolled initiative) with drag-and-drop narration order, 1-click Enhanced-First / Runners-First / Threats-First sorts, per-combatant Action pips supporting early Close Combat riposte/defense spending ('0 Act · Defend Only' alerts & Skip narration), Initiative Enhancement Amp Tiers (0-3 + Physical/Astral/VR realm toggles), 1-Edge Extra Action interrupts, Personal Edge & Shared Planning Pool (plus optional Shared Storytelling Threat Pool), explicit Wound Disadvantage tracking (Light Disadv auto-clearing at end of next narration, Serious Disadv, Stim Patch, optional Worsening Wounds), Fighting Spirit morale warnings, Range Band pills, and a full SRA2 Rules & Risk Quick-Ref drawer.
Interactions:
- `app.services.combat_engine`: all pure SRA2 narrative play mutations.
- `app.ui.components.combat.quick_modals`: `open_quick_sra2_dv_dialog`, `open_quick_conditions_dialog`, `open_stat_block_dialog`, `open_combatant_editor_dialog`.
- Dispatched from `app.ui.components.combat.play_view.render_play_view`.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import ui
from nicegui.events import SortableEventArguments

from app.builders.shadowrun_anarchy import GLITCH_SCALE, RISK_TABLE
from app.schemas.combat import CombatEncounterState, Combatant
from app.services.combat_engine import (
    Sra2NarrationSlot,
    adjust_sra2_edge,
    adjust_sra2_planning_pool,
    adjust_sra2_threat_pool,
    advance_sra2_narration,
    build_sra2_narration_slots,
    buy_sra2_extra_action,
    reorder_sra2_narration_slots,
    reset_sra2_encounter,
    skip_sra2_narration,
    sort_sra2_narration_slots,
    spend_sra2_action,
    spotlight_sra2_slot,
    sra2_actions_remaining,
    sra2_can_buy_extra_action,
    sra2_effective_init_tier,
    sra2_morale_warning,
    sra2_scene_edge_bonus,
    sra2_total_actions_this_turn,
    sra2_wound_status,
    start_sra2_new_turn,
    start_sra2_scene_edge,
    toggle_sra2_wound_box,
)
from app.ui.components.combat.quick_modals import (
    open_combatant_editor_dialog,
    open_quick_conditions_dialog,
    open_quick_sra2_dv_dialog,
)
from app.ui.components.combat.setup_view import render_source_link
from app.ui.components.sheet.reorder_ui import render_drag_handle
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]

_DISP_BORDER = {
    "friendly": "border-l-emerald-500",
    "neutral": "border-l-amber-400",
    "enemy": "border-l-rose-500",
}

_RANGE_CYCLE = {"close": "short", "short": "medium", "medium": "long", "long": "close"}
_RANGE_LABELS = {
    "close": ("Close", "Up to 2m — Close Combat / simultaneous riposte"),
    "short": ("Short", "3–15m — 1 narration to Close"),
    "medium": ("Med", "16–60m — 2 narrations to Short"),
    "long": ("Long", "60m+ — 3 narrations to Medium"),
}

_ARCHETYPE_LABELS = {
    "pc": ("PC", "green-4"),
    "prime_npc": ("Prime", "purple-3"),
    "regular_npc": ("NPC", "blue-grey-4"),
}

_INIT_TIER_TIPS = {
    1: "Init Amp Tier 1: +1 Edge/scene (or 1/fight bonus action for Regular NPC), unlimited Edge extra actions/turn; acts ahead of unenhanced when unclear.",
    2: "Init Amp Tier 2: +1 Action/narration (2 base actions), +1 Edge/scene (or 1/fight bonus action for Regular NPC), unlimited Edge extra actions/turn.",
    3: "Init Amp Tier 3: +1 Action/narration (2 base actions), +2 Edge/scene, unlimited Edge extra actions/turn.",
}

MAX_INLINE_CONDITIONS = 2


def render_sra2_play_view(
    *,
    encounter_id: str,
    system_style: str,
    user,
    ui_state: dict,
    get_state: Callable[[], CombatEncounterState],
    save_state: SaveStateFn,
    refresh_view: Callable[[], None],
    on_switch_to_setup: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Render Shadowrun: Anarchy 2.0 Narrative Play Mode (Narration Order, Actions, Edge, Wounds & Disadvantage)."""
    state = get_state()
    enc_sra2 = state.sra2
    slots = build_sra2_narration_slots(state, include_hidden=False)
    hidden_combatants = [c for c in state.combatants if not c.visible]
    expanded_ids: set[str] = ui_state.setdefault("play_expanded_ids", set())

    # Synchronize auto-expand when active_slot_id changes.
    last_active_slot = ui_state.get("last_active_slot_id")
    if state.auto_expand_active and state.active_slot_id != last_active_slot:
        ui_state["last_active_slot_id"] = state.active_slot_id
        expanded_ids.clear()
        if state.active_slot_id:
            active_slot_obj = next((s for s in slots if s.slot_id == state.active_slot_id), None)
            if active_slot_obj is not None:
                for m in active_slot_obj.members:
                    expanded_ids.add(m.id)

    active_slot = next((s for s in slots if s.slot_id == state.active_slot_id), None)

    # Compute who currently suffers Wound Disadvantage across visible combatants
    disadv_combatants: list[tuple[str, str]] = []
    for sl in slots:
        for m in sl.members:
            wst = sra2_wound_status(m.sra2, worsening_wounds=enc_sra2.worsening_wounds)
            if wst["has_disadv"] and not wst["incapacitated"]:
                disadv_combatants.append((m.name, str(wst["label"])))

    ungranted_scene_edge = sum(
        sra2_scene_edge_bonus(c.sra2)
        for c in state.combatants
        if c.visible and not c.sra2.scene_edge_granted
    )

    def _emit_notices(notices: list[str]) -> None:
        for msg in notices:
            if not msg:
                continue
            low = msg.lower()
            ntype = (
                "negative"
                if "disaster" in low
                else ("warning" if ("0 actions" in low or "0 left" in low or "no edge" in low or "max 1" in low) else "info")
            )
            ui.notify(msg, type=ntype, position="top", timeout=5500 if ntype != "info" else 3800, close_button=True)

    async def _next_narration() -> None:
        updated, notices = advance_sra2_narration(get_state())
        await save_state(updated)
        _emit_notices(notices)

    async def _new_turn() -> None:
        updated, notices = start_sra2_new_turn(get_state(), spotlight_first=False)
        await save_state(updated)
        notify_success(f"Turn {updated.round} — Actions, Movement & Narrations reset")
        _emit_notices(notices)

    async def _spotlight(slot_id: str) -> None:
        updated, notices = spotlight_sra2_slot(get_state(), slot_id)
        await save_state(updated)
        _emit_notices(notices)

    async def _skip(slot_id: str) -> None:
        updated, notices = skip_sra2_narration(get_state(), slot_id)
        await save_state(updated)
        _emit_notices(notices)

    async def _sort_order(mode: str) -> None:
        updated, msg = sort_sra2_narration_slots(get_state(), mode=mode)  # type: ignore[arg-type]
        await save_state(updated)
        notify_success(msg)

    async def _grant_scene_edge() -> None:
        updated, notices = start_sra2_scene_edge(get_state())
        await save_state(updated)
        _emit_notices(notices)

    async def _reset_scene() -> None:
        updated = reset_sra2_encounter(get_state())
        ui_state["last_active_slot_id"] = None
        expanded_ids.clear()
        await save_state(updated)
        notify_success("Reset SRA2 encounter to Turn 1")

    async def _spend_action(cid: str, delta: int) -> None:
        updated, msg = spend_sra2_action(get_state(), cid, delta=delta)
        await save_state(updated)
        if msg:
            _emit_notices([msg])

    async def _buy_extra_action(cid: str, *, use_planning: bool = False) -> None:
        updated, notices = buy_sra2_extra_action(get_state(), cid, use_planning_pool=use_planning)
        await save_state(updated)
        _emit_notices(notices)

    async def _adj_edge(cid: str, delta: int) -> None:
        updated, notices = adjust_sra2_edge(get_state(), cid, delta)
        await save_state(updated)
        _emit_notices(notices)

    async def _adj_planning(delta: int) -> None:
        updated, notices = adjust_sra2_planning_pool(get_state(), delta)
        await save_state(updated)
        _emit_notices(notices)

    async def _adj_threat(delta: int) -> None:
        updated, notices = adjust_sra2_threat_pool(get_state(), delta)
        await save_state(updated)
        _emit_notices(notices)

    async def _reset_threat_zero() -> None:
        live = get_state().model_copy(deep=True)
        live.sra2.threat_pool = 0
        await save_state(live)
        notify_success("Threat Pool reset to 0 after Disaster")

    async def _toggle_move(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.sra2.moved_this_turn = not c.sra2.moved_this_turn
        await save_state(live)

    async def _toggle_realm_active(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.sra2.init_realm_active = not c.sra2.init_realm_active
                # Clamp actions_spent if base actions dropped from 2 to 1
                max_act = sra2_total_actions_this_turn(c.sra2)
                if c.sra2.actions_spent > max_act:
                    c.sra2.actions_spent = max_act
        await save_state(live)

    async def _cycle_range(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.sra2.range_band = _RANGE_CYCLE.get(c.sra2.range_band, "short")  # type: ignore[assignment]
        await save_state(live)

    async def _toggle_wound(cid: str, kind: str, idx: int | None = None) -> None:
        updated = toggle_sra2_wound_box(get_state(), cid, kind, idx)  # type: ignore[arg-type]
        await save_state(updated)

    async def _toggle_concentrating(cid: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.concentrating = not c.concentrating
        await save_state(live)

    async def _save_note(cid: str, note_text: str) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                if c.notes == note_text:
                    return
                c.notes = note_text[:2000]
        await save_state(live)

    async def _set_visible(cid: str, visible: bool) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.visible = visible
        await save_state(live)

    async def _reveal_all_hidden() -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            c.visible = True
        await save_state(live)
        notify_success("All hidden wave combatants revealed")

    async def _toggle_auto_expand(val: bool) -> None:
        live = get_state().model_copy(deep=True)
        live.auto_expand_active = val
        await save_state(live)

    def _open_waves_dialog() -> None:
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-full max-w-md").style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label(f"Hidden / Reserve Waves ({len(hidden_combatants)})").classes("text-lg font-bold text-white")
                if hidden_combatants:
                    async def _show_all():
                        await _reveal_all_hidden()
                        dlg.close()

                    ui.button("Reveal All", icon="visibility", on_click=_show_all, color=None).props(
                        "flat dense no-caps"
                    ).classes("text-cyan-300 text-xs")

            if not hidden_combatants:
                ui.label("No hidden wave combatants.").classes("text-xs text-gray-500 italic py-2")
            else:
                with ui.column().classes("w-full gap-1.5"):
                    for hc in hidden_combatants:
                        with ui.row().classes(
                            "w-full items-center justify-between bg-slate-900/70 border border-gray-800 rounded px-2 py-1"
                        ):
                            with ui.row().classes("items-center gap-2"):
                                ui.label(hc.name).classes("text-sm text-white font-medium")
                                ui.label(
                                    f"Arm {hc.sra2.armor} · P {'/'.join(str(x) for x in hc.sra2.phys_thresholds)}"
                                ).classes("text-xs text-gray-400 font-mono")

                            async def _reveal_one(cid=hc.id):
                                await _set_visible(cid, True)
                                dlg.close()

                            ui.button("Reveal", icon="visibility", on_click=_reveal_one).props(
                                "unelevated dense size=sm color=primary"
                            )

            with ui.row().classes("w-full justify-end mt-3"):
                ui.button("Close", on_click=dlg.close, color=None).props("flat").classes("text-slate-400")
        dlg.open()

    def _open_rules_dialog() -> None:
        live_enc = get_state().sra2
        with ui.context.client.content:
            dlg = ui.dialog()
            dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
        with dlg, ui.card().classes("w-full max-w-2xl max-h-[86vh] overflow-y-auto").style(DIALOG_CARD_STYLE):
            with ui.row().classes("w-full items-center justify-between mb-2"):
                ui.label("Shadowrun: Anarchy 2.0 — Combat & Rules Reference").classes("text-lg font-bold text-cyan-300")
                ui.button(icon="close", on_click=dlg.close, color=None).props(
                    'flat round dense aria-label="Close"'
                ).classes("text-slate-400")

            # Optional Rule Toggles
            with ui.card().classes("w-full p-2.5 bg-slate-900/70 border border-cyan-900/60 mb-2"):
                ui.label("Optional Encounter Rules").classes("text-xs font-bold uppercase tracking-wider text-cyan-300 mb-1")
                with ui.row().classes("w-full items-center gap-4 flex-wrap"):
                    async def _toggle_threat(e):
                        lv = get_state().model_copy(deep=True)
                        lv.sra2.use_threat_pool = bool(e.value)
                        if lv.sra2.use_threat_pool and lv.sra2.planning_pool_start == 0 and lv.sra2.planning_pool > 0:
                            lv.sra2.planning_pool_start = lv.sra2.planning_pool
                        await save_state(lv)

                    ui.switch(
                        "Shared Storytelling Threat Pool (p. 127)",
                        value=live_enc.use_threat_pool,
                        on_change=_toggle_threat,
                    ).props("dense color=red-5").classes("text-xs text-slate-200")

                    async def _toggle_worsening(e):
                        lv = get_state().model_copy(deep=True)
                        lv.sra2.worsening_wounds = bool(e.value)
                        await save_state(lv)

                    ui.switch(
                        "Darker & More Lethal: Worsening Wounds (p. 69)",
                        value=live_enc.worsening_wounds,
                        on_change=_toggle_worsening,
                    ).props("dense color=amber").classes("text-xs text-slate-200")

                with ui.row().classes("w-full items-center gap-3 mt-2"):
                    start_pool_in = ui.number(
                        "Starting Legwork Pool (Threat Disaster cap)",
                        value=live_enc.planning_pool_start,
                        min=0,
                        max=99,
                        step=1,
                    ).props("dense outlined dark").classes("w-64 text-xs")

                    async def _apply_start_pool():
                        lv = get_state().model_copy(deep=True)
                        val = max(0, min(99, int(start_pool_in.value or 0)))
                        lv.sra2.planning_pool_start = val
                        if lv.sra2.planning_pool == 0 and val > 0:
                            lv.sra2.planning_pool = val
                        await save_state(lv)
                        notify_success(f"Starting Legwork Pool set to {val}")

                    ui.button("Set", on_click=_apply_start_pool).props("outline dense size=sm color=cyan")

            # Core Rules Summary
            sections = [
                (
                    "Turns, Narrations & Close Combat (pp. 65–67)",
                    [
                        "Narration Order follows the story — no dice rolls. Initiating side goes first; if unclear, Initiative-Enhanced characters go first. Order stays fixed across turns unless a major event changes it.",
                        "Each narration grants: 1 Movement + 1 Significant Action (2 with Init Amp Tier 2+) + minor actions.",
                        "Close Combat / Astral / Cybercombat is simultaneous: defending only costs 0 actions, while riposting, grappling, fleeing, or taking Advantage on defense spends 1 action early.",
                        "If a character spends all actions early before their narration, they can only Defend (unless they spend 1 Edge for an Extra Action), Move, or Skip their narration.",
                    ],
                ),
                (
                    "Initiative Enhancement Amps (pp. 61, 81)",
                    [
                        "Non-stacking (only highest active tier applies). May be limited to Physical, Astral, or VR.",
                        "Tier 1 (+2): +1 Edge per action scene & unlimited Edge extra actions per turn (Regular NPC: +1 bonus action once per combat).",
                        "Tier 2 (+5): Tier 1 + 1 extra Action per narration (2 base actions/turn).",
                        "Tier 3 (+7): Tier 2 + 1 more Edge per action scene (+2 Edge/scene total).",
                    ],
                ),
                (
                    "Wounds & Disadvantage (pp. 67–69)",
                    [
                        "Damage strictly beats threshold (DV > Light / Serious / Incap; DV ≤ Light = no wound).",
                        "Light Wound: Disadvantage (hits on 6s only) on all Tests until the end of their next narration. Consecutive light wounds extend Disadvantage until the end of the next narration after they stop taking them.",
                        "Serious Wound: Disadvantage on all Tests until healed (suppressed by a Stim Patch; +1 Light wound after 15 min).",
                        "Incapacitated: Cannot act, move, or attempt Tests.",
                    ],
                ),
                (
                    "Spending Edge (p. 77)",
                    [
                        "1 Edge — Reroll all dice (same Risk Dice; glitches stay, no new glitches).",
                        "1 Edge — Gain Advantage (hits on 4+) or cancel Disadvantage (announce before rolling).",
                        "1 Edge — Extra Action at ANY time, even interrupting another narration (max 1/turn without Init Amp T1+).",
                        "1 Edge — Special Effect or Temporary Equipment (non-weapon, 1 scene).",
                        "1–4 Edge — Flashback (default 2 Edge; Planning Pool or Personal Edge).",
                    ],
                ),
                (
                    "Ranges & Movement (p. 66)",
                    [
                        "Close (≤2m) ↔ Short (3–15m): 1 narration · Short ↔ Medium (16–60m): 2 narrations · Medium ↔ Long (60m+): 3 narrations.",
                        "1 Edge can increase movement speed if narratively or Amp-supported.",
                    ],
                ),
                (
                    "Fighting Spirit Morale (p. 82)",
                    [
                        "Null: Avoids combat, surrenders if threatened · Low: Ceases at 1st Light wound or ≥1/4 allies down.",
                        "High: Ceases at 1st Serious wound or ≥1/2 allies down · Extreme: Fights until Incap or ≥3/4 allies down.",
                    ],
                ),
            ]
            for heading, bullets in sections:
                ui.label(heading).classes("text-xs font-bold uppercase tracking-wider text-indigo-300 mt-2")
                for b in bullets:
                    ui.label(f"• {b}").classes("text-xs text-slate-300 pl-2")

            ui.separator().classes("my-2")
            ui.label("Risk Dice & Glitches Reference (pp. 70–71)").classes("text-xs font-bold uppercase tracking-wider text-amber-300 mb-1")
            cols = [
                {"name": "rr", "label": "RR", "field": "rr", "align": "center"},
                {"name": "low", "label": "Low", "field": "low", "align": "center"},
                {"name": "normal", "label": "Normal", "field": "normal", "align": "center"},
                {"name": "high", "label": "High", "field": "high", "align": "center"},
                {"name": "extreme", "label": "Extreme", "field": "extreme", "align": "center"},
            ]
            ui.table(columns=cols, rows=RISK_TABLE, row_key="rr").props("dense flat bordered dark hide-bottom").classes("w-full")
            ui.label(GLITCH_SCALE).classes("text-[11px] text-amber-200/90 mt-1")
        dlg.open()

    # --- Sticky Narrative Control Bar ---
    with ui.card().classes("w-full p-3 mb-3 border border-cyan-900/70 bg-slate-900/85 gap-2"):
        # Row 1: Turn & Spotlight (left) | Encounter-wide Wound Disadv & Shared Pools (right)
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.badge(f"Turn {state.round}", color="cyan-9").classes("text-sm font-bold px-2.5 py-1 font-mono")
                if active_slot is not None:
                    ui.label(f"Spotlight: {active_slot.name}").classes("text-sm font-semibold text-cyan-200")
                else:
                    ui.label("Narrative Order — click Next Narration or spotlight any slot").classes(
                        "text-xs text-gray-400 italic"
                    )

            with ui.row().classes("items-center gap-2 flex-wrap"):
                if disadv_combatants:
                    disadv_tip = "Combatants currently suffering Wound Disadvantage (hits on 6s only): " + ", ".join(
                        f"{nm} ({lbl})" for nm, lbl in disadv_combatants
                    )
                    shown_names = ", ".join(nm for nm, _ in disadv_combatants[:2])
                    if len(disadv_combatants) > 2:
                        disadv_badge_txt = f"Wound Disadv ({len(disadv_combatants)}): {shown_names} +{len(disadv_combatants) - 2}"
                    else:
                        disadv_badge_txt = f"Wound Disadv: {shown_names}"
                    ui.badge(
                        disadv_badge_txt,
                        color="amber-9",
                    ).props("outline").classes("text-[11px] font-semibold text-amber-300").tooltip(disadv_tip)

                with ui.row().classes(
                    "items-center gap-1 px-2 py-0.5 rounded bg-slate-950/70 border border-amber-800/60"
                ).tooltip(
                    "Shared Team Planning Pool (Legwork Edge, pp. 78–80). Spend for plan-linked bonuses & flashbacks."
                ):
                    ui.label("Planning").classes("text-[11px] font-semibold text-amber-300")
                    ui.button(
                        icon="remove",
                        on_click=lambda: _adj_planning(-1),
                        color=None,
                    ).props("flat round dense size=xs").classes("text-amber-300").props(
                        'aria-label="Decrease Planning Pool"'
                    )
                    ui.label(str(enc_sra2.planning_pool)).classes("text-xs font-mono font-bold text-white min-w-[16px] text-center")
                    ui.button(
                        icon="add",
                        on_click=lambda: _adj_planning(1),
                        color=None,
                    ).props("flat round dense size=xs").classes("text-amber-300").props(
                        'aria-label="Increase Planning Pool"'
                    )

                if enc_sra2.use_threat_pool:
                    cap = enc_sra2.planning_pool_start
                    is_disaster = cap > 0 and enc_sra2.threat_pool > cap
                    t_border = "border-red-500 bg-red-950/50" if is_disaster else "border-rose-800/60 bg-slate-950/70"
                    t_label = f"{enc_sra2.threat_pool}/{cap}" if cap > 0 else str(enc_sra2.threat_pool)
                    with ui.row().classes(f"items-center gap-1 px-2 py-0.5 rounded border {t_border}").tooltip(
                        "Shared Storytelling Threat Pool (p. 127): +1 on PC Edge spend & GM Turn; spend 1 for NPC Edge or 3 for Story Event. Exceeding starting Legwork Pool triggers Disaster!"
                    ):
                        ui.label("DISASTER!" if is_disaster else "Threat").classes(
                            "text-[11px] font-bold text-red-300" if is_disaster else "text-[11px] font-semibold text-rose-300"
                        )
                        ui.button(icon="remove", on_click=lambda: _adj_threat(-1), color=None).props(
                            "flat round dense size=xs"
                        ).classes("text-rose-300").props('aria-label="Decrease Threat Pool"')
                        ui.label(t_label).classes("text-xs font-mono font-bold text-white min-w-[20px] text-center")
                        ui.button(icon="add", on_click=lambda: _adj_threat(1), color=None).props(
                            "flat round dense size=xs"
                        ).classes("text-rose-300").props('aria-label="Increase Threat Pool"')
                        if is_disaster:
                            ui.button("Reset 0", on_click=_reset_threat_zero, color="red-9").props(
                                "unelevated dense no-caps size=xs"
                            ).classes("text-[10px] px-1.5")

        # Row 2: Scene flow controls (left) | Rules & Reference button (bottom-right under Planning Pool)
        with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
            with ui.row().classes("items-center gap-1.5 flex-wrap"):
                ui.button("Next Narration", icon="skip_next", on_click=_next_narration).props(
                    "unelevated dense color=primary"
                )
                ui.button("New Turn", icon="replay", on_click=_new_turn, color=None).props(
                    "outline dense no-caps"
                ).classes("text-cyan-300 text-xs").tooltip(
                    "Start next Turn: resets Actions, Movement & Acted flags (Narration Order stays fixed)"
                )

                order_btn = ui.button("Order", icon="sort", color=None).props("outline dense no-caps").classes(
                    "text-slate-300 text-xs"
                ).tooltip("Quick-sort Narration Order (SRA2 p. 66)")
                with order_btn, ui.menu().classes("bg-slate-900 border border-slate-700 text-white"):
                    ui.menu_item(
                        "Initiative-Enhanced First (p. 66)",
                        on_click=lambda: _sort_order("enhanced_first"),
                    ).props("dense")
                    ui.menu_item(
                        "Runners Act First",
                        on_click=lambda: _sort_order("runners_first"),
                    ).props("dense")
                    ui.menu_item(
                        "Threats Act First",
                        on_click=lambda: _sort_order("threats_first"),
                    ).props("dense")

                if ungranted_scene_edge > 0:
                    ui.button(
                        f"Scene +{ungranted_scene_edge}E",
                        icon="bolt",
                        on_click=_grant_scene_edge,
                        color=None,
                    ).props("outline dense no-caps").classes("text-amber-300 text-xs").tooltip(
                        "Grant start-of-scene bonus Edge from Initiative Enhancement Amps (+1E T1-2, +2E T3)"
                    )

                if hidden_combatants:
                    ui.button(
                        f"Waves ({len(hidden_combatants)})",
                        icon="visibility_off",
                        on_click=_open_waves_dialog,
                        color=None,
                    ).props("outline dense no-caps").classes("text-cyan-300 text-xs")

                ui.button("Reset", icon="restart_alt", on_click=_reset_scene, color=None).props(
                    "flat dense"
                ).classes("text-slate-400 text-xs").tooltip("Reset Turn to 1 and restore all turn actions")

                ui.switch(
                    "Auto-expand",
                    value=state.auto_expand_active,
                    on_change=lambda e: _toggle_auto_expand(bool(e.value)),
                ).props("dense").classes("text-xs text-gray-300 ml-1")

            ui.button("Rules", icon="menu_book", on_click=_open_rules_dialog, color=None).props(
                "outline dense no-caps"
            ).classes("text-cyan-300 text-xs bg-cyan-950/30").tooltip(
                "SRA2 Combat Rules, Risk Table & Optional Threat Pool / Worsening Wounds"
            )

    if not slots:
        with ui.card().classes("w-full p-8 text-center"):
            ui.label("No visible combatants in Play Mode.").classes("text-base font-semibold text-slate-200")
            if hidden_combatants:
                ui.label(
                    f"{len(hidden_combatants)} hidden wave combatant(s) waiting — click 'Waves' above to reveal them."
                ).classes("text-xs text-cyan-300 mt-1")
            else:
                ui.label("Switch to Setup Mode to add runners and threats.").classes("text-xs text-gray-400 mt-1")
                if on_switch_to_setup is not None:
                    ui.button(
                        "Switch to Setup Mode",
                        icon="tune",
                        on_click=on_switch_to_setup,
                    ).props("unelevated dense color=primary").classes("mt-3")
        return

    can_drag_slots = len(slots) >= 2

    # --- Render One SRA2 Combatant Row ---
    def _render_combatant_row(
        c: Combatant,
        *,
        slot: Sra2NarrationSlot,
        order_idx: int,
        is_active: bool,
        in_group: bool,
    ):
        w = c.sra2
        is_expanded = c.id in expanded_ids
        border_cls = _DISP_BORDER.get(c.disposition, "border-l-rose-500")
        is_down = bool(w.incapacitated)
        eff_tier = sra2_effective_init_tier(w)
        total_acts = sra2_total_actions_this_turn(w)
        rem_acts = sra2_actions_remaining(w)
        wound_st = sra2_wound_status(w, worsening_wounds=enc_sra2.worsening_wounds)
        morale_msg = sra2_morale_warning(c, state)

        def _toggle_expand():
            if c.id in expanded_ids:
                expanded_ids.discard(c.id)
            else:
                expanded_ids.add(c.id)
            refresh_view()

        row_bg = "bg-cyan-950/35" if (is_active and not in_group) else ("bg-slate-900/45" if (slot.narration_done and not in_group) else "bg-slate-900/80")
        ring_cls = " ring-2 ring-cyan-400" if (is_active and not in_group) else ""
        down_cls = " opacity-60" if is_down else ""

        with ui.column().classes(
            f"w-full gap-0 rounded border border-gray-800 border-l-4 {border_cls} {row_bg}{ring_cls}{down_cls}"
        ) as row_container:
            with ui.row().classes(
                "w-full items-center justify-between gap-2 px-2.5 py-1.5 cursor-pointer flex-wrap"
            ).on("click", _toggle_expand):
                # Left cluster: Drag handle, #Order, Spotlight/Acted/Skip, Name, Archetype, Init Amp, Morale
                with ui.row().classes("items-center gap-1.5 flex-1 min-w-[200px] flex-wrap"):
                    if not in_group:
                        if can_drag_slots:
                            render_drag_handle(
                                handle_class="sra2-drag-handle",
                                tooltip="Drag to reorder Narration Order (no dice rolls in SRA2)",
                            )
                        ui.badge(f"#{order_idx}", color="cyan-9" if is_active else "grey-9").classes(
                            "text-[11px] font-mono font-bold"
                        )
                        with ui.row().classes("items-center gap-1 no-wrap").on("click.stop", lambda: None):
                            if is_active:
                                ui.badge("SPOTLIGHT", color="cyan-7").classes("text-[10px] font-bold")
                                ui.button(
                                    "Skip",
                                    on_click=lambda sid=slot.slot_id: _skip(sid),
                                    color=None,
                                ).props("flat dense no-caps size=xs").classes("text-slate-300 text-[10px] px-1").tooltip(
                                    "Finish/skip narration (clears Light wound Disadvantage)"
                                )
                            elif slot.narration_done:
                                ui.badge("Acted", color="grey-8").props("outline").classes("text-[10px] text-gray-400")
                                ui.button(
                                    icon="play_arrow",
                                    on_click=lambda sid=slot.slot_id: _spotlight(sid),
                                    color=None,
                                ).props("flat round dense size=xs").classes("text-slate-400").tooltip(
                                    "Re-spotlight this narration"
                                )
                            elif not is_down:
                                ui.button(
                                    "Spotlight",
                                    on_click=lambda sid=slot.slot_id: _spotlight(sid),
                                    color="cyan-9",
                                ).props("outline dense no-caps size=xs").classes("text-[10px] px-1.5 text-cyan-200")
                                if rem_acts == 0:
                                    ui.button(
                                        "Skip",
                                        on_click=lambda sid=slot.slot_id: _skip(sid),
                                        color=None,
                                    ).props("flat dense no-caps size=xs").classes("text-amber-300 text-[10px] px-1").tooltip(
                                        "All actions already spent early — skip narration (clears Light wound Disadv)"
                                    )

                    name_cls = "text-sm font-bold " + ("line-through text-gray-400" if is_down else "text-white")
                    ui.label(c.name).classes(name_cls)

                    with ui.row().classes("items-center gap-1 no-wrap").on("click.stop", lambda: None):
                        render_source_link(c, encounter_id, system_style, user)
                        if c.keep:
                            ui.icon("push_pin", size="xs").classes("text-amber-400").tooltip("Keep (PC / Party NPC)")

                        arch_lbl, arch_col = _ARCHETYPE_LABELS.get(w.archetype, ("NPC", "blue-grey-4"))
                        ui.badge(arch_lbl, color=arch_col).props("outline").classes("text-[10px] font-mono")

                        # Initiative Enhancement Tier pill (clickable if realm-limited to toggle VR/Astral/Physical!)
                        if w.init_tier > 0:
                            realm_sfx = "" if w.init_realm == "all" else f" {w.init_realm.upper()}"
                            tier_tip = _INIT_TIER_TIPS.get(w.init_tier, "")
                            if w.init_realm != "all":
                                state_txt = "ACTIVE" if w.init_realm_active else "INACTIVE"
                                ui.button(
                                    f"T{w.init_tier}{realm_sfx}",
                                    icon="bolt",
                                    on_click=lambda cid=c.id: _toggle_realm_active(cid),
                                    color="cyan-8" if w.init_realm_active else "grey-8",
                                ).props(
                                    ("unelevated" if w.init_realm_active else "outline") + " dense no-caps size=xs"
                                ).classes("text-[10px] px-1.5 font-mono").tooltip(
                                    f"{tier_tip} Realm ({w.init_realm.upper()}) is {state_txt} — click to toggle."
                                )
                            else:
                                ui.badge(f"⚡ T{w.init_tier}", color="cyan-9").classes("text-[10px] font-mono").tooltip(tier_tip)

                        if c.concentrating:
                            ui.button(
                                "S",
                                on_click=lambda cid=c.id: _toggle_concentrating(cid),
                                color="purple-8",
                            ).props("unelevated dense size=xs").classes("text-[10px] font-bold px-1.5").tooltip(
                                "Sustaining spell (click to toggle)"
                            )

                        if morale_msg:
                            ui.badge("Morale!", color="red-9").classes("text-[10px] font-bold").tooltip(morale_msg)

                # Middle cluster: Action Pips, Move, +Extra Action, Edge
                with ui.row().classes("items-center gap-1.5 flex-wrap").on("click.stop", lambda: None):
                    if not is_down:
                        with ui.row().classes("items-center gap-1 no-wrap"):
                            ui.label("Act").classes("text-[10px] uppercase tracking-wider text-slate-400 font-semibold")
                            base_acts = 2 if eff_tier >= 2 else 1
                            for a_idx in range(total_acts):
                                is_spent = a_idx < w.actions_spent
                                is_edge_act = a_idx >= base_acts
                                pip_lbl = f"E{a_idx - base_acts + 1}" if is_edge_act else str(a_idx + 1)
                                pip_col = "grey-8" if is_spent else ("amber-8" if is_edge_act else "cyan-8")
                                pip_props = "outline" if is_spent else "unelevated"
                                delta_click = -1 if is_spent else 1
                                tip_txt = (
                                    "Spent action — click to restore"
                                    if is_spent
                                    else "Available Action — click to spend (works early for Close Combat riposte/defense!)"
                                )
                                ui.button(
                                    pip_lbl,
                                    on_click=lambda cid=c.id, d=delta_click: _spend_action(cid, d),
                                    color=pip_col,
                                ).props(
                                    f'{pip_props} dense size=xs aria-label="{c.name} Action {a_idx + 1}"'
                                ).classes(
                                    "min-w-[22px] px-1 text-[10px] font-mono font-bold"
                                    + (" text-gray-500 line-through" if is_spent else "")
                                ).tooltip(tip_txt)

                        if rem_acts == 0:
                            ui.badge("Defend Only", color="amber-10").props("outline").classes(
                                "text-[10px] font-semibold text-amber-300"
                            ).tooltip(
                                "0 Actions left this turn — in Close Combat can only Defend (unless spending 1 Edge for an Extra Action; p. 66)."
                            )

                        # Move toggle
                        ui.button(
                            "Move",
                            icon="directions_run",
                            on_click=lambda cid=c.id: _toggle_move(cid),
                            color="grey-8" if w.moved_this_turn else "teal-9",
                        ).props(
                            ("outline" if w.moved_this_turn else "unelevated") + " dense no-caps size=xs"
                        ).classes(
                            "text-[10px] px-1.5" + (" text-gray-500 line-through" if w.moved_this_turn else "")
                        ).tooltip(
                            "Movement used this turn (click to restore)"
                            if w.moved_this_turn
                            else "1 Movement available this turn (click when used)"
                        )

                        # +Extra Action button (1 Edge interrupt, or Regular NPC 1/combat bonus action)
                        can_buy, buy_tip = sra2_can_buy_extra_action(
                            w,
                            planning_pool=enc_sra2.planning_pool if w.archetype == "pc" else 0,
                        )
                        if w.archetype in ("pc", "prime_npc"):
                            use_plan_fallback = w.archetype == "pc" and w.edge_current <= 0 and enc_sra2.planning_pool > 0
                            btn_lbl = "+Act (Plan)" if use_plan_fallback else "+Act (1E)"
                            btn = ui.button(
                                btn_lbl,
                                on_click=lambda cid=c.id, up=use_plan_fallback: _buy_extra_action(cid, use_planning=up),
                                color="amber-9" if can_buy else None,
                            ).props(
                                f'outline dense no-caps size=xs aria-label="Buy extra action for {c.name}"'
                            ).classes(
                                "text-[10px] px-1.5 " + ("text-amber-300" if can_buy else "text-gray-600")
                            ).tooltip(buy_tip)
                            if not can_buy:
                                btn.disable()
                        elif eff_tier >= 1:
                            btn = ui.button(
                                "+Act (1/fight)",
                                on_click=lambda cid=c.id: _buy_extra_action(cid),
                                color="amber-9" if can_buy else None,
                            ).props(
                                f'outline dense no-caps size=xs aria-label="Use bonus action for {c.name}"'
                            ).classes(
                                "text-[10px] px-1.5 " + ("text-amber-300" if can_buy else "text-gray-600")
                            ).tooltip(buy_tip)
                            if not can_buy:
                                btn.disable()

                    # Personal Edge stepper (PCs & Prime NPCs)
                    if w.archetype in ("pc", "prime_npc"):
                        with ui.row().classes(
                            "items-center gap-0.5 px-1.5 py-0.5 rounded bg-slate-950/70 border border-amber-900/50"
                        ).tooltip("Personal Edge (1E: Reroll, Advantage, Extra Action, Special Effect, Temp Gear; p. 77)"):
                            ui.button(
                                icon="remove",
                                on_click=lambda cid=c.id: _adj_edge(cid, -1),
                                color=None,
                            ).props(f'flat round dense size=xs aria-label="Spend Edge for {c.name}"').classes("text-amber-300")
                            ui.label(f"E:{w.edge_current}").classes("text-[11px] font-mono font-bold text-amber-200 px-0.5")
                            ui.button(
                                icon="add",
                                on_click=lambda cid=c.id: _adj_edge(cid, 1),
                                color=None,
                            ).props(f'flat round dense size=xs aria-label="Gain Edge for {c.name}"').classes("text-amber-300")

                # Right-middle cluster: Range, Armor, Wounds, Disadvantage badge, DV
                with ui.row().classes("items-center gap-1.5 flex-wrap").on("click.stop", lambda: None):
                    rng_lbl, rng_tip = _RANGE_LABELS.get(w.range_band, ("Short", ""))
                    ui.button(
                        rng_lbl,
                        on_click=lambda cid=c.id: _cycle_range(cid),
                        color="blue-grey-4",
                    ).props("outline dense no-caps size=xs").classes("text-[10px] font-mono text-slate-300 px-1.5").tooltip(
                        f"Range Band: {rng_tip} (click to cycle Close / Short / Med / Long)"
                    )

                    ui.badge(f"Arm {w.armor}", color="cyan-9").classes("text-[11px] font-mono")

                    with ui.row().classes("items-center gap-0.5 no-wrap"):
                        ui.label("L").classes("text-[11px] text-amber-300 font-bold")
                        for l_idx, l_val in enumerate(w.light):
                            ui.checkbox(
                                value=l_val,
                                on_change=lambda _, cid=c.id, i=l_idx: _toggle_wound(cid, "light", i),
                            ).props("dense color=amber").tooltip(
                                "Light wound — imposes Disadvantage until end of next narration (p. 67)"
                            )
                        ui.label("S").classes("text-[11px] text-orange-400 font-bold ml-1")
                        for s_idx, s_val in enumerate(w.serious):
                            ui.checkbox(
                                value=s_val,
                                on_change=lambda _, cid=c.id, i=s_idx: _toggle_wound(cid, "serious", i),
                            ).props("dense color=deep-orange").tooltip(
                                "Serious wound — imposes Disadvantage until healed (p. 68)"
                            )
                        ui.label("I").classes("text-[11px] text-red-400 font-bold ml-1")
                        ui.checkbox(
                            value=w.incapacitated,
                            on_change=lambda _, cid=c.id: _toggle_wound(cid, "incap"),
                        ).props("dense color=red").tooltip("Incapacitated — cannot act or move")

                    # Explicit Wound Disadvantage pill
                    w_lbl = str(wound_st["label"])
                    if w_lbl:
                        sev = str(wound_st["severity"])
                        w_col = (
                            "red-9"
                            if sev == "critical"
                            else ("deep-orange-9" if sev == "danger" else ("teal-9" if sev == "teal" else "amber-9"))
                        )
                        if w_lbl == "DISADV (Light)" and not enc_sra2.worsening_wounds:
                            ui.button(
                                w_lbl,
                                on_click=lambda cid=c.id: _toggle_wound(cid, "light_disadv"),
                                color=w_col,
                            ).props("unelevated dense no-caps size=xs").classes(
                                "text-[10px] font-bold px-1.5"
                            ).tooltip(str(wound_st["tooltip"]) + " (Click to manually clear)")
                        else:
                            ui.badge(w_lbl, color=w_col).classes("text-[10px] font-bold").tooltip(str(wound_st["tooltip"]))

                    ui.button(
                        "DV",
                        on_click=lambda cid=c.id, act=is_active: open_quick_sra2_dv_dialog(
                            get_state, cid, save_state, is_active_narration=act
                        ),
                        color="red-10",
                    ).props("outline dense size=xs no-caps").classes("text-xs px-1.5").tooltip(
                        "Apply incoming DV against wound thresholds (DV > L / S / I)"
                    )

                # Right cluster: Conditions + Expand chevron
                with ui.row().classes("items-center gap-1 flex-wrap").on("click.stop", lambda: None):
                    visible_conds = c.conditions[:MAX_INLINE_CONDITIONS]
                    overflow_conds = c.conditions[MAX_INLINE_CONDITIONS:]

                    for cond in visible_conds:
                        dur = f" {cond.rounds_remaining}r" if cond.rounds_remaining is not None else ""
                        chip = ui.badge(f"{cond.name}{dur}", color="amber-9").classes("text-[11px] cursor-pointer")
                        chip.on(
                            "click",
                            lambda _, cid=c.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                        )
                        if cond.note:
                            chip.tooltip(cond.note)

                    if overflow_conds:
                        all_summary = ", ".join(
                            f"{x.name} ({x.rounds_remaining}r)" if x.rounds_remaining is not None else x.name
                            for x in c.conditions
                        )
                        more_badge = ui.badge(f"+{len(overflow_conds)} more", color="amber-10").props("outline").classes(
                            "text-[11px] cursor-pointer"
                        )
                        more_badge.tooltip(f"All conditions: {all_summary}")
                        more_badge.on("click", lambda _: _toggle_expand())

                    ui.button(
                        "+ Cond",
                        on_click=lambda cid=c.id: open_quick_conditions_dialog(get_state, cid, system_style, save_state),
                        color=None,
                    ).props("flat dense no-caps size=xs").classes("text-amber-300 text-xs")

                    ui.button(
                        icon="expand_less" if is_expanded else "expand_more",
                        on_click=_toggle_expand,
                        color=None,
                    ).props("flat round dense size=xs").classes("text-slate-400").tooltip(
                        "Collapse details" if is_expanded else "Expand details"
                    )

            # Click-to-Expand Detail Drawer
            if is_expanded:
                ui.separator().classes("opacity-40")
                with ui.column().classes("w-full px-3 py-2 gap-2 bg-slate-950/45"):
                    if c.conditions:
                        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                            ui.label("Conditions:").classes("text-xs text-gray-500 font-semibold")
                            for cond in c.conditions:
                                bits = [cond.name]
                                if cond.rounds_remaining is not None:
                                    bits.append(f"{cond.rounds_remaining}r · {cond.tick_on}")
                                if cond.note:
                                    bits.append(cond.note)
                                b = ui.badge(" — ".join(bits), color="amber-9").classes("text-[11px] cursor-pointer")
                                b.on(
                                    "click",
                                    lambda _, cid=c.id: open_quick_conditions_dialog(
                                        get_state, cid, system_style, save_state
                                    ),
                                )

                    with ui.row().classes("w-full items-center gap-3 flex-wrap"):
                        ui.badge(
                            f"Physical DV > {' / '.join(str(x) for x in w.phys_thresholds)}",
                            color="red-4",
                        ).props("outline").classes("text-xs font-mono bg-red-950/40")
                        ui.badge(
                            f"Mental DV > {' / '.join(str(x) for x in w.mental_thresholds)}",
                            color="purple-3",
                        ).props("outline").classes("text-xs font-mono bg-purple-950/40")
                        if w.fighting_spirit != "none":
                            ui.badge(
                                f"Fighting Spirit: {w.fighting_spirit.title()}",
                                color="red-3" if morale_msg else "blue-grey-3",
                            ).props("outline").classes("text-xs")
                        ui.checkbox(
                            "Stim Patch",
                            value=w.stim_patch_active,
                            on_change=lambda _, cid=c.id: _toggle_wound(cid, "stim"),
                        ).props("dense color=teal").classes("text-xs text-teal-300").tooltip(
                            "Suppresses Serious wound Disadvantage (+1 Light wound after 15 min; under Worsening Wounds suppresses Light only)"
                        )
                        if not enc_sra2.worsening_wounds:
                            ui.checkbox(
                                "Light Wound Disadvantage",
                                value=w.light_wound_disadv,
                                on_change=lambda _, cid=c.id: _toggle_wound(cid, "light_disadv"),
                            ).props("dense color=amber").classes("text-xs text-amber-300").tooltip(
                                "Active until end of next narration (auto-set when taking a Light wound)"
                            )

                    if morale_msg:
                        ui.label(f"⚠ {morale_msg}").classes("text-xs text-rose-300 font-medium")

                    mod_rows = [
                        ("Vulnerabilities", c.vulnerabilities, "red-3"),
                        ("Resistances", c.resistances, "blue-3"),
                        ("Immunities", c.immunities, "purple-3"),
                        ("Condition Immunities", c.condition_immunities, "blue-grey-3"),
                    ]
                    present_mods = [(lbl, val, col) for lbl, val, col in mod_rows if val]
                    if present_mods:
                        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                            for lbl, val, col in present_mods:
                                ui.badge(f"{lbl}: {val}", color=col).props("outline").classes("text-xs")

                    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                        note_in = ui.input(
                            value=c.notes,
                            placeholder="Combat notes (tactics, cover, sustained spells, ammo…)",
                        ).props("dense outlined").classes("flex-1 min-w-[200px] text-xs")
                        note_in.on("blur", lambda _, ni=note_in, cid=c.id: _save_note(cid, ni.value or ""))
                        note_in.on("keydown.enter", lambda _, ni=note_in, cid=c.id: _save_note(cid, ni.value or ""))

                        ui.button(
                            "Sustaining",
                            icon="psychology",
                            on_click=lambda cid=c.id: _toggle_concentrating(cid),
                            color="purple-8" if c.concentrating else None,
                        ).props(
                            ("unelevated" if c.concentrating else "outline") + " dense no-caps size=xs"
                        ).classes("text-xs" + ("" if c.concentrating else " text-purple-300"))

                        ui.button(
                            "Edit",
                            icon="edit",
                            on_click=lambda cid=c.id: open_combatant_editor_dialog(
                                get_state, system_style, save_state, editing_id=cid
                            ),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-indigo-300 text-xs")

                        ui.button(
                            "Hide",
                            icon="visibility_off",
                            on_click=lambda cid=c.id: _set_visible(cid, False),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-slate-400 text-xs").tooltip(
                            "Move back to Hidden / Reserve Waves"
                        )
        return row_container

    # --- Render Ordered Narrative Queue (Sortable via drag-and-drop) ---
    slot_id_by_el_id: dict[int, str] = {}
    with ui.column().classes("w-full gap-2") as queue_col:
        for idx, slot in enumerate(slots, start=1):
            is_active = slot.slot_id == state.active_slot_id
            if slot.is_group:
                ring_cls = "ring-2 ring-cyan-400 bg-cyan-950/25" if is_active else ("bg-slate-900/35" if slot.narration_done else "bg-slate-900/50")
                with ui.card().classes(f"w-full p-2.5 border border-cyan-900/70 {ring_cls}") as grp_card:
                    slot_id_by_el_id[grp_card.id] = slot.slot_id
                    with ui.row().classes("w-full items-center justify-between gap-2 mb-1.5 flex-wrap"):
                        with ui.row().classes("items-center gap-2 flex-wrap"):
                            if can_drag_slots:
                                render_drag_handle(
                                    handle_class="sra2-drag-handle",
                                    tooltip="Drag to reorder Narration Order",
                                )
                            ui.badge(f"#{idx}", color="cyan-8" if is_active else "grey-9").classes(
                                "text-[11px] font-mono font-bold"
                            )
                            ui.icon("workspaces", size="xs").classes("text-cyan-400")
                            ui.label(slot.name).classes("text-sm font-bold text-white")
                            ui.badge(f"{len(slot.members)} in group · 1 GM Narration", color="cyan-9").props("outline").classes("text-[10px]")
                            if slot.max_init_tier > 0:
                                ui.badge(f"⚡ T{slot.max_init_tier}", color="cyan-9").classes("text-[10px] font-mono")
                            if is_active:
                                ui.badge("SPOTLIGHT", color="cyan-7").classes("text-[10px] font-bold")
                            elif slot.narration_done:
                                ui.badge("Acted", color="grey-8").props("outline").classes("text-[10px] text-gray-400")

                        with ui.row().classes("items-center gap-1"):
                            if is_active:
                                ui.button("Skip / Done", on_click=lambda sid=slot.slot_id: _skip(sid), color=None).props(
                                    "flat dense no-caps size=xs"
                                ).classes("text-slate-300 text-xs")
                            else:
                                ui.button(
                                    "Re-Spotlight" if slot.narration_done else "Spotlight",
                                    on_click=lambda sid=slot.slot_id: _spotlight(sid),
                                    color="cyan-9",
                                ).props("outline dense no-caps size=xs").classes("text-xs text-cyan-200")
                                if not slot.narration_done:
                                    ui.button("Skip", on_click=lambda sid=slot.slot_id: _skip(sid), color=None).props(
                                        "flat dense no-caps size=xs"
                                    ).classes("text-slate-400 text-xs")

                    with ui.column().classes("w-full gap-1.5 pl-2"):
                        for member in slot.members:
                            _render_combatant_row(
                                member,
                                slot=slot,
                                order_idx=idx,
                                is_active=is_active,
                                in_group=True,
                            )
            else:
                solo_el = _render_combatant_row(
                    slot.members[0],
                    slot=slot,
                    order_idx=idx,
                    is_active=is_active,
                    in_group=False,
                )
                slot_id_by_el_id[solo_el.id] = slot.slot_id

    if can_drag_slots:
        async def _on_queue_drag(e: SortableEventArguments) -> None:
            if e.old_index == e.new_index:
                return
            new_order = [
                slot_id_by_el_id[ch.id]
                for ch in e.target.default_slot.children
                if ch.id in slot_id_by_el_id
            ]
            if not new_order:
                return
            updated = reorder_sra2_narration_slots(get_state(), new_order)
            await save_state(updated)
            notify_success("Narration order updated")

        queue_col.make_sortable(
            handle=".sra2-drag-handle",
            animation=0.15,
            on_end=_on_queue_drag,
        )
