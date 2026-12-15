"""
AI Helper Docstring
Purpose: Global floating non-blocking pop-up Dice Roller & Roll Log mounted from `build_header()` across every authenticated page. Supports 4 fast-switchable modes (Foundry-style polyhedral d20/5e tray with left/right-click die builder & smart KH/KL, Shadowrun: Anarchy 2.0 dice pool + Risk Dice/RR/Glitch scale, Draw Steel 2d10 Power Roll + quick d10/d6/d3, and Daggerheart 2d12 Hope/Fear Duality + GM d20) with automatic page-system detection and DB-backed roll history (last 25 rolls persisted in `User.preferences["dice_log"]`).
Interactions:
- `app.services.dice_engine`: pure parsing, rolling, and rule evaluators.
- `app.services.user_service.update_user_preferences`: asynchronously persists `dice_log` and `dice_mode` into `users.preferences`.
- `app.ui.components.header`: mounts `build_dice_roller_trigger()`.
- `app.ui.pages.character_sheet` & `app.ui.pages.combat`: call `set_active_dice_system(style)` once loaded so the tray defaults to the active game's roller.
"""

from __future__ import annotations

import asyncio
from typing import Any, Callable
from weakref import WeakKeyDictionary

from nicegui import context as nicegui_context, ui

from app.rule_systems import SheetStyle
from app.services.dice_engine import (
    DaggerheartAdv,
    DiceExpressionError,
    DrawSteelEdgeBane,
    KeepMode,
    ROLLER_MODES,
    RollerMode,
    STANDARD_DICE_SIDES,
    Sra2Condition,
    Sra2RiskLevel,
    build_standard_formula,
    reroll_entry,
    roll_daggerheart_duality,
    roll_daggerheart_gm_d20,
    roll_draw_steel_die,
    roll_draw_steel_power,
    roll_sra2_pool,
    roll_standard_expression,
    roller_mode_for_style,
    sra2_recommended_risk_dice,
)
from app.services.session import service_session
from app.services.user_service import MAX_DICE_LOG_ENTRIES, update_user_preferences
from app.ui.auth import current_user_context, current_user_preferences
from app.ui.theme import notify_error


# Per-NiceGUI-client callback registry so pages can auto-select the roller mode
# once their character or encounter finishes loading (even via defer_load).
_CLIENT_SYSTEM_SETTERS: WeakKeyDictionary[Any, Callable[[RollerMode], None]] = WeakKeyDictionary()


def set_active_dice_system(style: SheetStyle | str | None) -> None:
    """Default the current tab's dice roller mode to match `style` (unless user manually switched)."""
    try:
        client = nicegui_context.client
    except Exception:
        return
    setter = _CLIENT_SYSTEM_SETTERS.get(client)
    if callable(setter):
        setter(roller_mode_for_style(style))


# Crisp inline SVG polyhedral silhouettes matching Foundry's dice tray look.
_DIE_SVGS: dict[int, str] = {
    4: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
        '<polygon points="14,3 25,23 3,23" fill="rgba(226,232,240,0.08)"/>'
        '<line x1="14" y1="3" x2="14" y2="23" stroke-opacity="0.45"/>'
        "</svg>"
    ),
    6: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
        '<rect x="4" y="4" width="20" height="20" rx="3" fill="rgba(226,232,240,0.08)"/>'
        "</svg>"
    ),
    8: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
        '<polygon points="14,2 25,14 14,26 3,14" fill="rgba(226,232,240,0.08)"/>'
        '<polygon points="14,6 21,14 14,22 7,14" stroke-opacity="0.45"/>'
        "</svg>"
    ),
    10: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
        '<polygon points="14,2 25,11 22,19 14,26 6,19 3,11" fill="rgba(226,232,240,0.08)"/>'
        '<polyline points="3,11 14,15 25,11" stroke-opacity="0.45"/>'
        '<line x1="14" y1="2" x2="14" y2="26" stroke-opacity="0.35"/>'
        "</svg>"
    ),
    12: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
        '<polygon points="14,2 24,9 21,22 7,22 4,9" fill="rgba(226,232,240,0.08)"/>'
        '<polygon points="14,7 20,11 18,18 10,18 8,11" stroke-opacity="0.45"/>'
        "</svg>"
    ),
    20: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round">'
        '<polygon points="14,2 25,8 25,20 14,26 3,20 3,8" fill="rgba(226,232,240,0.08)"/>'
        '<polygon points="14,6 21,18 7,18" stroke-opacity="0.55"/>'
        '<line x1="14" y1="2" x2="14" y2="6" stroke-opacity="0.45"/>'
        '<line x1="25" y1="8" x2="21" y2="18" stroke-opacity="0.45"/>'
        '<line x1="3" y1="8" x2="7" y2="18" stroke-opacity="0.45"/>'
        "</svg>"
    ),
    100: (
        '<svg viewBox="0 0 28 28" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round">'
        '<polygon points="10,4 18,11 16,19 10,24 4,19 2,11" fill="rgba(226,232,240,0.08)"/>'
        '<polygon points="18,4 26,11 24,19 18,24 12,19 14,11" fill="rgba(226,232,240,0.06)"/>'
        "</svg>"
    ),
}

_MODE_META: tuple[tuple[RollerMode, str, str, str], ...] = (
    (
        "standard",
        "d20",
        "#6366F1",
        "Polyhedral dice tray for 5e ('14/'24), A5e, Shadowdark, UM5, Voidrunner, GeneFunk & Carbon 2185",
    ),
    (
        "sra2",
        "SRA2",
        "#EC4899",
        "Shadowrun: Anarchy 2.0 — d6 dice pool with Risk Dice (2x hits), Risk Reduction & Glitch scale",
    ),
    (
        "draw_steel",
        "Draw Steel",
        "#E11D48",
        "Draw Steel — 2d10 Power Roll (Tiers 1–3, Edges/Banes, Nat 19–20 Crits) & quick 1d10/1d6/1d3",
    ),
    (
        "daggerheart",
        "Daggerheart",
        "#A855F7",
        "Daggerheart — 2d12 Duality Dice (Hope/Fear, Critical doubles, Adv/Disadv d6) & GM d20",
    ),
)

_BADGE_STYLES: dict[str, str] = {
    "crit": "background: rgba(245, 158, 11, 0.22); color: #FCD34D; border: 1px solid rgba(245, 158, 11, 0.55);",
    "fumble": "background: rgba(239, 68, 68, 0.22); color: #FCA5A5; border: 1px solid rgba(239, 68, 68, 0.55);",
    "warning": "background: rgba(249, 115, 22, 0.22); color: #FDBA74; border: 1px solid rgba(249, 115, 22, 0.5);",
    "hope": "background: rgba(16, 185, 129, 0.2); color: #6EE7B7; border: 1px solid rgba(16, 185, 129, 0.45);",
    "fear": "background: rgba(168, 85, 247, 0.22); color: #D8B4FE; border: 1px solid rgba(168, 85, 247, 0.5);",
    "tier1": "background: rgba(100, 116, 139, 0.25); color: #CBD5E1; border: 1px solid rgba(148, 163, 184, 0.4);",
    "tier2": "background: rgba(59, 130, 246, 0.22); color: #93C5FD; border: 1px solid rgba(59, 130, 246, 0.5);",
    "tier3": "background: rgba(16, 185, 129, 0.22); color: #6EE7B7; border: 1px solid rgba(16, 185, 129, 0.5);",
    "muted": "background: rgba(71, 85, 105, 0.25); color: #94A3B8; border: 1px solid rgba(100, 116, 139, 0.35);",
}


def build_dice_roller_trigger() -> None:
    """Render the top-bar dice toggle button and mount the floating non-blocking dice roller tray."""
    me = current_user_context()
    prefs = current_user_preferences()

    saved_mode = str(prefs.get("dice_mode") or "standard")
    initial_mode: RollerMode = saved_mode if saved_mode in ROLLER_MODES else "standard"
    initial_log = prefs.get("dice_log")
    log_entries: list[dict[str, Any]] = (
        [dict(e) for e in initial_log[:MAX_DICE_LOG_ENTRIES] if isinstance(e, dict)]
        if isinstance(initial_log, list)
        else []
    )

    state: dict[str, Any] = {
        "open": False,
        "mode": initial_mode,
        "user_pinned_mode": False,
        "log": log_entries,
        # Standard tray state
        "dice_counts": {s: 0 for s in STANDARD_DICE_SIDES},
        "std_mod": 0,
        "std_crit_min": 20,  # 20 | 19 | 18
        "keep_mode": "none",  # "none" | "kh" | "kl"
        "auto_bumped_d20": False,
        "formula": "",
        # SRA2 state
        "sra2_pool": 8,
        "sra2_risk": 2,
        "sra2_rr": 0,
        "sra2_cond": "normal",  # "disadvantage" | "normal" | "advantage"
        "sra2_threshold": None,
        # Draw Steel state
        "ds_mod": 0,
        "ds_edge": "normal",  # "double_bane" | "bane" | "normal" | "edge" | "double_edge"
        # Daggerheart state
        "dh_mod": 0,
        "dh_adv": "normal",  # "disadvantage" | "normal" | "advantage"
    }

    pending_persist_tasks: set[asyncio.Task] = set()

    def _schedule_pref_save(patch: dict[str, Any]) -> None:
        """Update in-request prefs snapshot immediately and write to Postgres in background."""
        prefs.update(patch)

        async def _writer() -> None:
            try:
                async with service_session() as session:
                    await update_user_preferences(session, me.id, patch)
            except Exception:
                # Non-fatal: keep rolling snappy even if a background write races disconnect.
                pass

        try:
            task = asyncio.create_task(_writer())
            pending_persist_tasks.add(task)
            task.add_done_callback(pending_persist_tasks.discard)
        except RuntimeError:
            pass

    def _record_roll(entry: dict[str, Any]) -> None:
        state["log"] = [entry, *state["log"]][:MAX_DICE_LOG_ENTRIES]
        _log_section.refresh()
        _schedule_pref_save({"dice_log": state["log"]})

    def _sync_standard_formula() -> None:
        state["formula"] = build_standard_formula(
            state["dice_counts"],
            state["std_mod"],
            state["keep_mode"],
        )

    def _set_mode(new_mode: RollerMode, *, user_initiated: bool) -> None:
        if new_mode not in ROLLER_MODES:
            return
        if user_initiated:
            state["user_pinned_mode"] = True
        elif state["user_pinned_mode"]:
            return
        if state["mode"] != new_mode:
            state["mode"] = new_mode
            if user_initiated:
                _schedule_pref_save({"dice_mode": new_mode})
            if state["open"]:
                _tray_header_tabs.refresh()
                _controls_section.refresh()

    # Register auto-mode hook for this client so character_sheet / combat pages can set default mode.
    try:
        client = nicegui_context.client
        _CLIENT_SYSTEM_SETTERS[client] = lambda m: _set_mode(m, user_initiated=False)
    except Exception:
        pass

    # ------------------------------------------------------------------
    # Header trigger button
    # ------------------------------------------------------------------
    trigger_btn = (
        ui.button(icon="casino", color=None)
        .props('flat round aria-label="Dice Roller"')
        .classes("text-slate-300 hover:text-indigo-300")
    )
    trigger_btn.tooltip("Dice Roller — floating pop-up tray (supports 5e/d20, SRA2, Draw Steel & Daggerheart)")

    # ------------------------------------------------------------------
    # Floating non-blocking tray (mounted lazily when opened so closed
    # pages pay zero DOM overhead and never leak hidden mode labels).
    # ------------------------------------------------------------------
    with ui.context.client.content:
        @ui.refreshable
        def _tray_shell() -> None:
            if not state["open"]:
                return

            with ui.card().classes("dice-tray-popup"):
                # 1. Top title bar + 4-mode segmented switcher
                with ui.column().classes("w-full gap-2 px-3 pt-2.5 pb-2 border-b border-slate-700/60").style(
                    "background: rgba(15, 15, 26, 0.92);"
                ):
                    with ui.row().classes("w-full items-center justify-between no-wrap"):
                        with ui.row().classes("items-center gap-1.5"):
                            ui.icon("casino", size="18px").classes("text-indigo-400")
                            ui.label("Dice Roller").classes("text-sm font-semibold text-slate-100 tracking-tight")
                        close_btn = (
                            ui.button(icon="close", on_click=lambda: _set_open(False), color=None)
                            .props('flat round dense size=sm aria-label="Close Dice Roller"')
                            .classes("text-slate-400 hover:text-white")
                        )
                        close_btn.tooltip("Close Dice Roller")

                    _tray_header_tabs()

                # 2. Active Mode Controls
                _controls_section()

                # 3. Scrollable Roll Log
                _log_section()

        @ui.refreshable
        def _tray_header_tabs() -> None:
            if not state["open"]:
                return
            with ui.row().classes("w-full gap-1 no-wrap"):
                for mode_id, label, accent, tip in _MODE_META:
                    is_active = state["mode"] == mode_id
                    btn_style = (
                        f"background: {accent}; color: #FFFFFF; font-weight: 600;"
                        if is_active
                        else "background: rgba(39, 39, 60, 0.75); color: #CBD5E1;"
                    )
                    b = (
                        ui.button(
                            label,
                            on_click=lambda m=mode_id: _set_mode(m, user_initiated=True),
                            color=None,
                        )
                        .props("dense no-caps unelevated size=sm")
                        .classes("flex-1 text-xs rounded-md px-1.5 py-0.5")
                        .style(btn_style)
                    )
                    b.tooltip(tip)

        # 2. Active Mode Controls
        @ui.refreshable
        def _controls_section() -> None:
            if not state["open"]:
                return
            mode: RollerMode = state["mode"]
            with ui.column().classes("w-full gap-2 px-3 py-2.5 border-b border-slate-700/50"):
                if mode == "standard":
                    _render_standard_controls()
                elif mode == "sra2":
                    _render_sra2_controls()
                elif mode == "draw_steel":
                    _render_draw_steel_controls()
                else:
                    _render_daggerheart_controls()

        def _render_standard_controls() -> None:
            def _clear_standard_tray() -> None:
                state["dice_counts"] = {s: 0 for s in STANDARD_DICE_SIDES}
                state["std_mod"] = 0
                state["keep_mode"] = "none"
                state["auto_bumped_d20"] = False
                state["formula"] = ""
                _controls_section.refresh()

            def _do_standard_roll() -> None:
                expr = (state["formula"] or "").strip()
                if not expr:
                    expr = "1d20"
                try:
                    entry = roll_standard_expression(expr, crit_min=int(state["std_crit_min"]))
                except DiceExpressionError as exc:
                    notify_error(str(exc))
                    return
                _record_roll(entry)

            def _cycle_crit() -> None:
                cur = int(state["std_crit_min"])
                state["std_crit_min"] = 19 if cur == 20 else (18 if cur == 19 else 20)
                _controls_section.refresh()

            def _reset_crit() -> None:
                if int(state["std_crit_min"]) != 20:
                    state["std_crit_min"] = 20
                    _controls_section.refresh()

            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                formula_in = (
                    ui.input(
                        value=state["formula"],
                        placeholder="1d20 + 5  (click dice or type)",
                    )
                    .props('dense outlined dark aria-label="Roll formula"')
                    .classes("flex-1 font-mono text-sm")
                )
                formula_in.tooltip(
                    "Roll expression (e.g. 2d20kh + 1d4 + 3, 4d6kh3, 1d20cs>=19). Press Enter to roll."
                )
                formula_in.on_value_change(lambda e: state.__setitem__("formula", e.value or ""))
                formula_in.on("keydown.enter", lambda _: _do_standard_roll())

                crit_min = int(state["std_crit_min"])
                crit_lbl = "Crit 20" if crit_min == 20 else f"Crit {crit_min}+"
                crit_expanded = crit_min < 20
                crit_btn = (
                    ui.button(crit_lbl, on_click=_cycle_crit, color=None)
                    .props('dense no-caps unelevated size=xs aria-label="d20 Crit Range"')
                    .classes("px-2 py-1.5 font-mono text-[11px] font-semibold rounded-md shrink-0")
                    .style(
                        "background: rgba(245,158,11,0.28); color: #FDE68A; border: 1px solid rgba(245,158,11,0.75);"
                        if crit_expanded
                        else "background: #252538; color: #94A3B8; border: 1px solid rgba(148,163,184,0.22);"
                    )
                )
                crit_btn.on("contextmenu.prevent", lambda _: _reset_crit())
                crit_btn.tooltip(
                    f"d20 Critical Range ({'20 only' if crit_min == 20 else f'{crit_min}–20'}). "
                    "Left-click cycles 20 → 19+ → 18+ · Right-click resets to 20"
                )

                clr_tray_btn = (
                    ui.button(icon="backspace", on_click=_clear_standard_tray, color=None)
                    .props('flat round dense size=sm aria-label="Clear dice tray"')
                    .classes("text-slate-400 hover:text-white shrink-0")
                )
                clr_tray_btn.tooltip("Clear formula, dice counts, modifier, and KH/KL")

            # 7 Foundry-style polyhedral die buttons: left-click +1, right-click -1
            with ui.element("div").classes("w-full grid grid-cols-7 gap-1.5 pt-2"):
                for sides in STANDARD_DICE_SIDES:
                    cnt = int(state["dice_counts"].get(sides, 0))
                    active_cls = " is-active" if cnt > 0 else ""

                    def _add_die(s: int = sides) -> None:
                        state["dice_counts"][s] = min(99, int(state["dice_counts"].get(s, 0)) + 1)
                        if s == 20:
                            state["auto_bumped_d20"] = False
                        _sync_standard_formula()
                        _controls_section.refresh()

                    def _remove_die(s: int = sides) -> None:
                        cur = int(state["dice_counts"].get(s, 0))
                        if cur > 0:
                            state["dice_counts"][s] = cur - 1
                            if s == 20:
                                state["auto_bumped_d20"] = False
                            if all(v == 0 for v in state["dice_counts"].values()):
                                state["keep_mode"] = "none"
                            _sync_standard_formula()
                            _controls_section.refresh()

                    tile = (
                        ui.element("div")
                        .classes(f"dice-die-tile text-slate-200{active_cls}")
                        .props(f'role="button" tabindex="0" aria-label="d{sides}" data-die="{sides}"')
                    )
                    tile.on("click", lambda _, fn=_add_die: fn())
                    tile.on("contextmenu.prevent", lambda _, fn=_remove_die: fn())
                    tile.tooltip(f"d{sides} — Left-click: +1 · Right-click: -1")
                    with tile:
                        if cnt > 0:
                            ui.label(str(cnt)).classes("dice-count-badge")
                        ui.html(_DIE_SVGS[sides], sanitize=False).classes("leading-none pointer-events-none")
                        ui.label(f"d{sides}").classes(
                            "text-[10px] font-mono text-slate-400 leading-none mt-0.5 pointer-events-none"
                        )

            # Bottom control bar: [ - ] [ 0 ] [ + ] [ KH / KL ] [ Roll ]
            with ui.row().classes("w-full items-stretch gap-1.5 no-wrap mt-0.5"):
                def _adj_mod(delta: int) -> None:
                    state["std_mod"] = max(-99, min(99, int(state["std_mod"]) + delta))
                    _sync_standard_formula()
                    _controls_section.refresh()

                def _reset_mod() -> None:
                    if state["std_mod"] != 0:
                        state["std_mod"] = 0
                        _sync_standard_formula()
                        _controls_section.refresh()

                minus_btn = (
                    ui.button("-", on_click=lambda: _adj_mod(-1), color=None)
                    .props('dense unelevated aria-label="Decrease modifier"')
                    .classes("w-10 text-base font-bold rounded-lg text-slate-200")
                    .style("background: #27273C; border: 1px solid rgba(148,163,184,0.22);")
                )
                minus_btn.tooltip("Decrease flat modifier (-1)")

                mod_val = int(state["std_mod"])
                mod_txt = f"+{mod_val}" if mod_val > 0 else str(mod_val)
                mod_btn = (
                    ui.button(mod_txt, on_click=_reset_mod, color=None)
                    .props('dense unelevated aria-label="Flat modifier"')
                    .classes("w-12 font-mono text-sm font-bold rounded-lg text-white")
                    .style("background: #1F2033; border: 1px solid rgba(148,163,184,0.25);")
                )
                mod_btn.on("contextmenu.prevent", lambda _: _reset_mod())
                mod_btn.tooltip("Flat modifier added to roll (click or right-click to reset to 0)")

                plus_btn = (
                    ui.button("+", on_click=lambda: _adj_mod(1), color=None)
                    .props('dense unelevated aria-label="Increase modifier"')
                    .classes("w-10 text-base font-bold rounded-lg text-slate-200")
                    .style("background: #27273C; border: 1px solid rgba(148,163,184,0.22);")
                )
                plus_btn.tooltip("Increase flat modifier (+1)")

                def _toggle_keep(target: KeepMode) -> None:
                    cur: KeepMode = state["keep_mode"]
                    if cur == target:
                        # Turning keep mode OFF: revert an auto-bumped 2d20 back to 1d20.
                        state["keep_mode"] = "none"
                        if state["auto_bumped_d20"] and state["dice_counts"].get(20, 0) == 2:
                            state["dice_counts"][20] = 1
                        state["auto_bumped_d20"] = False
                    else:
                        # Turning KH or KL ON: smart auto-bump 0/1 d20 -> 2d20 for 1-click Adv/Disadv.
                        state["keep_mode"] = target
                        other_dice = any(
                            int(state["dice_counts"].get(s, 0)) > 0
                            for s in STANDARD_DICE_SIDES
                            if s != 20
                        )
                        d20_cnt = int(state["dice_counts"].get(20, 0))
                        if d20_cnt == 1 or (d20_cnt == 0 and not other_dice):
                            state["dice_counts"][20] = 2
                            state["auto_bumped_d20"] = True
                        elif d20_cnt == 0 and other_dice:
                            # Keep user's other dice (e.g. 4d6) untouched.
                            state["auto_bumped_d20"] = False
                    _sync_standard_formula()
                    _controls_section.refresh()

                with ui.column().classes("gap-1 justify-between"):
                    kh_active = state["keep_mode"] == "kh"
                    kl_active = state["keep_mode"] == "kl"
                    kh_btn = (
                        ui.button("KH", on_click=lambda: _toggle_keep("kh"), color=None)
                        .props('dense unelevated size=xs aria-label="Keep Highest (Advantage)"')
                        .classes("w-14 font-bold text-[11px] rounded px-2 py-0.5")
                        .style(
                            "background: #16A34A; color: #FFFFFF;"
                            if kh_active
                            else "background: #27273C; color: #CBD5E1; border: 1px solid rgba(148,163,184,0.22);"
                        )
                    )
                    kh_btn.tooltip("Keep Highest (Advantage) — auto-sets 2d20kh if 0–1 d20 selected")

                    kl_btn = (
                        ui.button("KL", on_click=lambda: _toggle_keep("kl"), color=None)
                        .props('dense unelevated size=xs aria-label="Keep Lowest (Disadvantage)"')
                        .classes("w-14 font-bold text-[11px] rounded px-2 py-0.5")
                        .style(
                            "background: #DC2626; color: #FFFFFF;"
                            if kl_active
                            else "background: #27273C; color: #CBD5E1; border: 1px solid rgba(148,163,184,0.22);"
                        )
                    )
                    kl_btn.tooltip("Keep Lowest (Disadvantage) — auto-sets 2d20kl if 0–1 d20 selected")

                roll_btn = (
                    ui.button("Roll", on_click=_do_standard_roll, color=None)
                    .props('unelevated no-caps aria-label="Roll Dice"')
                    .classes("flex-1 font-bold text-sm text-white rounded-lg")
                    .style("background: #4F46E5;")
                )
                roll_btn.tooltip("Roll the current expression (defaults to 1d20 if empty)")

        def _render_sra2_controls() -> None:
            pool = int(state["sra2_pool"])
            risk = min(pool, int(state["sra2_risk"]))
            state["sra2_risk"] = risk
            rr = int(state["sra2_rr"])
            cond: Sra2Condition = state["sra2_cond"]

            def _adj_pool(delta: int) -> None:
                nxt = max(1, min(40, int(state["sra2_pool"]) + delta))
                state["sra2_pool"] = nxt
                state["sra2_risk"] = min(nxt, int(state["sra2_risk"]))
                _controls_section.refresh()

            def _adj_risk(delta: int) -> None:
                state["sra2_risk"] = max(0, min(int(state["sra2_pool"]), int(state["sra2_risk"]) + delta))
                _controls_section.refresh()

            def _apply_risk_preset(level: Sra2RiskLevel) -> None:
                state["sra2_risk"] = sra2_recommended_risk_dice(state["sra2_rr"], level, state["sra2_pool"])
                _controls_section.refresh()

            def _set_rr(new_rr: int) -> None:
                state["sra2_rr"] = max(0, min(3, new_rr))
                _controls_section.refresh()

            def _set_cond(new_cond: Sra2Condition) -> None:
                state["sra2_cond"] = new_cond
                _controls_section.refresh()

            # Row 1: Total Dice Pool & Risk Dice steppers
            with ui.row().classes("w-full items-center justify-between gap-2 no-wrap"):
                with ui.column().classes("gap-0.5"):
                    ui.label("Dice Pool").classes("text-[11px] font-semibold text-slate-400 uppercase tracking-wider")
                    with ui.row().classes("items-center gap-1 no-wrap"):
                        ui.button("-2", on_click=lambda: _adj_pool(-2), color=None).props("dense unelevated size=xs").classes(
                            "px-1.5 rounded text-slate-300"
                        ).style("background:#27273C;").tooltip("Subtract 2 dice (e.g. wound / penalty)")
                        ui.button("-", on_click=lambda: _adj_pool(-1), color=None).props("dense unelevated size=xs").classes(
                            "w-6 rounded text-slate-200 font-bold"
                        ).style("background:#27273C;").tooltip("Decrease dice pool (-1)")
                        pool_badge = (
                            ui.button(f"{pool}d6", on_click=lambda: _adj_pool(1), color=None)
                            .props('dense unelevated size=sm aria-label="SRA2 Dice Pool"')
                            .classes("min-w-[50px] font-mono font-bold text-xs text-white rounded")
                            .style("background:#1F2033; border:1px solid rgba(236,72,153,0.45);")
                        )
                        pool_badge.on("contextmenu.prevent", lambda _: _adj_pool(-1))
                        pool_badge.tooltip(
                            "Total d6 pool (Skill + Attribute + Specialization). Left-click: +1 · Right-click: -1"
                        )
                        ui.button("+", on_click=lambda: _adj_pool(1), color=None).props("dense unelevated size=xs").classes(
                            "w-6 rounded text-slate-200 font-bold"
                        ).style("background:#27273C;").tooltip("Increase dice pool (+1)")
                        ui.button("+2", on_click=lambda: _adj_pool(2), color=None).props("dense unelevated size=xs").classes(
                            "px-1.5 rounded text-slate-300"
                        ).style("background:#27273C;").tooltip("Add 2 dice (e.g. Specialization +2)")

                with ui.column().classes("gap-0.5 items-end"):
                    ui.label("Risk Dice").classes("text-[11px] font-semibold text-amber-400 uppercase tracking-wider")
                    with ui.row().classes("items-center gap-1 no-wrap"):
                        ui.button("-", on_click=lambda: _adj_risk(-1), color=None).props("dense unelevated size=xs").classes(
                            "w-6 rounded text-slate-200 font-bold"
                        ).style("background:#27273C;").tooltip("Decrease Risk Dice (-1)")
                        risk_badge = (
                            ui.button(f"{risk}", on_click=lambda: _adj_risk(1), color=None)
                            .props('dense unelevated size=sm aria-label="SRA2 Risk Dice"')
                            .classes("min-w-[38px] font-mono font-bold text-xs text-amber-200 rounded")
                            .style("background:#2B1D1B; border:1px solid rgba(245,158,11,0.55);")
                        )
                        risk_badge.on("contextmenu.prevent", lambda _: _adj_risk(-1))
                        risk_badge.tooltip(
                            "Risk Dice replace normal dice in your pool. Risk hits count TWICE (2 hits), "
                            "and each 1 on a Risk Die causes a glitch (reduced by RR). Left-click: +1 · Right-click: -1"
                        )
                        ui.button("+", on_click=lambda: _adj_risk(1), color=None).props("dense unelevated size=xs").classes(
                            "w-6 rounded text-slate-200 font-bold"
                        ).style("background:#27273C;").tooltip("Increase Risk Dice (+1)")

            # Row 2: Risk Presets (using SRA2 RR table) + RR 0..3
            with ui.row().classes("w-full items-center justify-between gap-2 no-wrap"):
                with ui.row().classes("items-center gap-1 no-wrap"):
                    for lvl, lbl, tip in (
                        ("none", "0", "No Risk Dice (0 Risk)"),
                        ("low", "Low", "Low Risk preset from SRA2 Risk Table (~0.5% Critical Glitch)"),
                        ("normal", "Norm", "Normal Risk preset — SRA2 default (~3% Critical Glitch)"),
                        ("high", "High", "High Risk preset from SRA2 Risk Table (~7% Critical Glitch)"),
                        ("extreme", "Ext", "Extreme Risk preset from SRA2 Risk Table (10%+ Critical Glitch)"),
                    ):
                        rec = sra2_recommended_risk_dice(rr, lvl, pool)
                        is_match = risk == rec
                        b = (
                            ui.button(lbl, on_click=lambda l=lvl: _apply_risk_preset(l), color=None)
                            .props("dense no-caps unelevated size=xs")
                            .classes("px-1.5 text-[11px] rounded")
                            .style(
                                "background: rgba(245,158,11,0.28); color: #FDE68A; border: 1px solid rgba(245,158,11,0.6);"
                                if is_match
                                else "background: #252538; color: #94A3B8;"
                            )
                        )
                        b.tooltip(f"{tip} → sets {rec} Risk Dice at RR {rr}")

                with ui.row().classes("items-center gap-0.5 no-wrap"):
                    ui.label("RR").classes("text-[11px] font-semibold text-cyan-400 mr-0.5").tooltip(
                        "Risk Reduction (0–3): cancels up to RR '1's rolled on Risk Dice"
                    )
                    for r_val in (0, 1, 2, 3):
                        active = rr == r_val
                        rb = (
                            ui.button(str(r_val), on_click=lambda v=r_val: _set_rr(v), color=None)
                            .props("dense unelevated size=xs")
                            .classes("w-6 text-[11px] font-bold rounded")
                            .style(
                                "background: #0891B2; color: #FFFFFF;"
                                if active
                                else "background: #252538; color: #94A3B8;"
                            )
                        )
                        rb.tooltip(f"Risk Reduction {r_val}: ignores up to {r_val} '1's on Risk Dice")

            # Row 3: Adv / Norm / Disadv + Optional Threshold + Roll button
            with ui.row().classes("w-full items-center gap-1.5 no-wrap"):
                for c_id, c_lbl, c_col, c_tip in (
                    ("disadvantage", "Dis 6", "#DC2626", "Disadvantage: only 6s count as hits"),
                    ("normal", "5+", "#4F46E5", "Normal: 5s and 6s count as hits"),
                    ("advantage", "Adv 4+", "#16A34A", "Advantage: 4s, 5s, and 6s count as hits"),
                ):
                    active = cond == c_id
                    cb = (
                        ui.button(c_lbl, on_click=lambda c=c_id: _set_cond(c), color=None)
                        .props("dense no-caps unelevated size=xs")
                        .classes("px-2 py-1 text-[11px] font-semibold rounded")
                        .style(
                            f"background: {c_col}; color: #FFFFFF;"
                            if active
                            else "background: #252538; color: #CBD5E1;"
                        )
                    )
                    cb.tooltip(c_tip)

                thr_in = (
                    ui.number(
                        value=state["sra2_threshold"],
                        placeholder="Thr",
                        min=0,
                        max=30,
                        precision=0,
                    )
                    .props('dense standout="bg-slate-800 text-white" dark hide-bottom-space')
                    .classes("w-14 text-xs")
                    .style("max-height: 30px;")
                )
                thr_in.tooltip("Optional Test Threshold (leave blank/0 to just count total hits)")
                thr_in.on_value_change(
                    lambda e: state.__setitem__(
                        "sra2_threshold",
                        int(e.value) if e.value is not None and int(e.value) > 0 else None,
                    )
                )

                def _do_sra2_roll() -> None:
                    entry = roll_sra2_pool(
                        pool=state["sra2_pool"],
                        risk_dice=state["sra2_risk"],
                        risk_reduction=state["sra2_rr"],
                        condition=state["sra2_cond"],
                        threshold=state["sra2_threshold"],
                    )
                    _record_roll(entry)

                roll_sra_btn = (
                    ui.button("Roll Pool", on_click=_do_sra2_roll, color=None)
                    .props('unelevated no-caps dense aria-label="Roll SRA2 Pool"')
                    .classes("flex-1 font-bold text-xs text-white rounded-lg py-1.5")
                    .style("background: #EC4899;")
                )
                roll_sra_btn.tooltip(
                    f"Roll {pool - risk} normal d6 + {risk} Risk d6 (RR {rr}, hits on "
                    f"{'4+' if cond == 'advantage' else ('6' if cond == 'disadvantage' else '5+')})"
                )

        def _render_draw_steel_controls() -> None:
            mod = int(state["ds_mod"])
            edge: DrawSteelEdgeBane = state["ds_edge"]

            def _adj_ds_mod(delta: int) -> None:
                state["ds_mod"] = max(-20, min(20, int(state["ds_mod"]) + delta))
                _controls_section.refresh()

            def _reset_ds_mod() -> None:
                state["ds_mod"] = 0
                _controls_section.refresh()

            def _set_ds_edge(new_edge: DrawSteelEdgeBane) -> None:
                state["ds_edge"] = new_edge
                _controls_section.refresh()

            def _do_ds_power() -> None:
                _record_roll(roll_draw_steel_power(modifier=state["ds_mod"], edge_bane=state["ds_edge"]))

            # Row 1: Characteristic / Bonus stepper + Roll Power (2d10)
            with ui.row().classes("w-full items-center gap-1.5 no-wrap"):
                ui.label("Mod").classes("text-xs font-semibold text-slate-400").tooltip(
                    "Characteristic + Skill/Kit bonus added to 2d10 Power Roll"
                )
                ui.button("-", on_click=lambda: _adj_ds_mod(-1), color=None).props("dense unelevated").classes(
                    "w-8 font-bold rounded text-slate-200"
                ).style("background:#27273C;").tooltip("Decrease Power Roll modifier (-1)")
                mod_txt = f"+{mod}" if mod > 0 else str(mod)
                m_btn = (
                    ui.button(mod_txt, on_click=_reset_ds_mod, color=None)
                    .props('dense unelevated aria-label="Draw Steel modifier"')
                    .classes("w-12 font-mono font-bold text-sm text-white rounded")
                    .style("background:#1F2033; border:1px solid rgba(225,29,72,0.45);")
                )
                m_btn.on("contextmenu.prevent", lambda _: _reset_ds_mod())
                m_btn.tooltip("Characteristic / skill modifier (click or right-click to reset to 0)")
                ui.button("+", on_click=lambda: _adj_ds_mod(1), color=None).props("dense unelevated").classes(
                    "w-8 font-bold rounded text-slate-200"
                ).style("background:#27273C;").tooltip("Increase Power Roll modifier (+1)")

                pwr_btn = (
                    ui.button("Roll 2d10 Power", on_click=_do_ds_power, color=None)
                    .props('unelevated no-caps aria-label="Roll Draw Steel Power Roll"')
                    .classes("flex-1 font-bold text-xs text-white rounded-lg py-1.5")
                    .style("background: #E11D48;")
                )
                pwr_btn.tooltip(
                    "Roll Draw Steel 2d10 Power Roll: Tier 1 (≤11) · Tier 2 (12–16) · Tier 3 (17+) · Nat 19–20 = CRITICAL!"
                )

            # Row 2: 5-state Edges & Banes bar
            with ui.row().classes("w-full gap-1 no-wrap"):
                for e_id, e_lbl, e_col, e_tip in (
                    ("double_bane", "2× Bane", "#991B1B", "Double Bane: Downgrade result by 1 Tier (min Tier 1)"),
                    ("bane", "Bane -2", "#DC2626", "Bane: -2 penalty to the Power Roll"),
                    ("normal", "Normal", "#475569", "No Edges or Banes"),
                    ("edge", "Edge +2", "#0D9488", "Edge: +2 bonus to the Power Roll"),
                    ("double_edge", "2× Edge", "#16A34A", "Double Edge: Upgrade result by 1 Tier (max Tier 3)"),
                ):
                    active = edge == e_id
                    eb = (
                        ui.button(e_lbl, on_click=lambda v=e_id: _set_ds_edge(v), color=None)
                        .props("dense no-caps unelevated size=xs")
                        .classes("flex-1 text-[11px] font-semibold rounded px-1 py-1")
                        .style(
                            f"background: {e_col}; color: #FFFFFF;"
                            if active
                            else "background: #252538; color: #CBD5E1;"
                        )
                    )
                    eb.tooltip(e_tip)

            # Row 3: Quick Utility Dice (1d10 Initiative, 1d10, 1d6, 1d3, raw 2d10)
            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                ui.label("Quick:").classes("text-[11px] text-slate-400 mr-0.5")
                for q_lbl, q_sides, q_cnt, q_purp, q_tip in (
                    ("1d10 Init", 10, 1, "initiative", "Roll 1d10 Initiative (6+ Heroes go first · 1–5 Director goes first)"),
                    ("1d10", 10, 1, "", "Roll a single 1d10"),
                    ("1d6", 6, 1, "", "Roll 1d6"),
                    ("1d3", 3, 1, "", "Roll 1d3 (Heroic Resource / random)"),
                    ("2d10", 10, 2, "", "Roll raw 2d10 (highlights Nat 19–20 Crit)"),
                ):
                    qb = (
                        ui.button(
                            q_lbl,
                            on_click=lambda s=q_sides, c=q_cnt, p=q_purp: _record_roll(
                                roll_draw_steel_die(s, count=c, purpose=p)
                            ),
                            color=None,
                        )
                        .props("dense no-caps unelevated size=xs")
                        .classes("flex-1 font-mono text-[11px] text-slate-200 rounded py-0.5")
                        .style("background: #27273C; border: 1px solid rgba(148,163,184,0.2);")
                    )
                    qb.tooltip(q_tip)

        def _render_daggerheart_controls() -> None:
            mod = int(state["dh_mod"])
            adv: DaggerheartAdv = state["dh_adv"]

            def _adj_dh_mod(delta: int) -> None:
                state["dh_mod"] = max(-20, min(30, int(state["dh_mod"]) + delta))
                _controls_section.refresh()

            def _reset_dh_mod() -> None:
                state["dh_mod"] = 0
                _controls_section.refresh()

            def _set_dh_adv(new_adv: DaggerheartAdv) -> None:
                state["dh_adv"] = new_adv
                _controls_section.refresh()

            def _do_duality() -> None:
                _record_roll(roll_daggerheart_duality(modifier=state["dh_mod"], advantage=state["dh_adv"]))

            def _do_gm(override_adv: DaggerheartAdv | None = None) -> None:
                use_adv = override_adv if override_adv is not None else state["dh_adv"]
                _record_roll(roll_daggerheart_gm_d20(modifier=state["dh_mod"], advantage=use_adv))

            # Row 1: Modifier stepper + Roll Duality (2d12 Hope + Fear)
            with ui.row().classes("w-full items-center gap-1.5 no-wrap"):
                ui.label("Mod").classes("text-xs font-semibold text-slate-400").tooltip(
                    "Trait + Experience modifier added to your Duality or GM d20 roll"
                )
                ui.button("-", on_click=lambda: _adj_dh_mod(-1), color=None).props("dense unelevated").classes(
                    "w-8 font-bold rounded text-slate-200"
                ).style("background:#27273C;").tooltip("Decrease modifier (-1)")
                mod_txt = f"+{mod}" if mod > 0 else str(mod)
                m_btn = (
                    ui.button(mod_txt, on_click=_reset_dh_mod, color=None)
                    .props('dense unelevated aria-label="Daggerheart modifier"')
                    .classes("w-12 font-mono font-bold text-sm text-white rounded")
                    .style("background:#1F2033; border:1px solid rgba(168,85,247,0.5);")
                )
                m_btn.on("contextmenu.prevent", lambda _: _reset_dh_mod())
                m_btn.tooltip("Trait / Experience modifier (click or right-click to reset to 0)")
                ui.button("+", on_click=lambda: _adj_dh_mod(1), color=None).props("dense unelevated").classes(
                    "w-8 font-bold rounded text-slate-200"
                ).style("background:#27273C;").tooltip("Increase modifier (+1)")

                dual_btn = (
                    ui.button("Roll Duality (2d12)", on_click=_do_duality, color=None)
                    .props('unelevated no-caps aria-label="Roll Daggerheart Duality Dice"')
                    .classes("flex-1 font-bold text-xs text-white rounded-lg py-1.5")
                    .style("background: linear-gradient(90deg, #D97706 0%, #9333EA 100%);")
                )
                dual_btn.tooltip(
                    "Roll Gold Hope d12 + Purple Fear d12 + Mod. Doubles = Critical Success (+1 Hope & clear 1 Stress)!"
                )

            # Row 2: Advantage (+1d6) / Normal / Disadvantage (-1d6)
            with ui.row().classes("w-full gap-1.5 no-wrap"):
                for a_id, a_lbl, a_col, a_tip in (
                    ("disadvantage", "Disadv (-1d6)", "#DC2626", "Disadvantage: subtract 1d6 from Duality total (or 2d20kl on GM d20)"),
                    ("normal", "Normal", "#475569", "Standard Duality roll (no extra d6)"),
                    ("advantage", "Adv (+1d6)", "#16A34A", "Advantage: add 1d6 to Duality total (or 2d20kh on GM d20)"),
                ):
                    active = adv == a_id
                    ab = (
                        ui.button(a_lbl, on_click=lambda v=a_id: _set_dh_adv(v), color=None)
                        .props("dense no-caps unelevated size=xs")
                        .classes("flex-1 text-[11px] font-semibold rounded py-1")
                        .style(
                            f"background: {a_col}; color: #FFFFFF;"
                            if active
                            else "background: #252538; color: #CBD5E1;"
                        )
                    )
                    ab.tooltip(a_tip)

            # Row 3: GM d20 quick rolls + 1-click jump to Damage polyhedral tray
            with ui.row().classes("w-full items-center gap-1 no-wrap"):
                ui.label("GM:").classes("text-[11px] text-slate-400 mr-0.5")
                ui.button("1d20", on_click=lambda: _do_gm(), color=None).props("dense no-caps unelevated size=xs").classes(
                    "flex-1 font-mono text-[11px] text-slate-200 rounded py-0.5"
                ).style("background:#27273C; border:1px solid rgba(148,163,184,0.2);").tooltip(
                    "Roll GM Adversary 1d20 + Mod (applies current Adv/Disadv toggle as 2d20kh/2d20kl)"
                )
                ui.button("Adv d20", on_click=lambda: _do_gm("advantage"), color=None).props("dense no-caps unelevated size=xs").classes(
                    "flex-1 font-mono text-[11px] text-emerald-300 rounded py-0.5"
                ).style("background:#27273C; border:1px solid rgba(16,185,129,0.3);").tooltip(
                    "Quick GM roll with Advantage (2d20kh + Mod)"
                )
                ui.button("Dis d20", on_click=lambda: _do_gm("disadvantage"), color=None).props("dense no-caps unelevated size=xs").classes(
                    "flex-1 font-mono text-[11px] text-rose-300 rounded py-0.5"
                ).style("background:#27273C; border:1px solid rgba(244,63,94,0.3);").tooltip(
                    "Quick GM roll with Disadvantage (2d20kl + Mod)"
                )
                ui.button("Damage →", on_click=lambda: _set_mode("standard", user_initiated=True), color=None).props(
                    "dense no-caps unelevated size=xs"
                ).classes("px-2 text-[11px] text-indigo-300 rounded py-0.5").style(
                    "background: rgba(99,102,241,0.16); border: 1px solid rgba(99,102,241,0.35);"
                ).tooltip("Switch to the d20/Polyhedral tray to roll multi-die weapon damage")

        # 3. Scrollable Roll Log (max 25 entries, newest first)
        @ui.refreshable
        def _log_section() -> None:
            if not state["open"]:
                return
            entries: list[dict[str, Any]] = state["log"]
            with ui.column().classes("w-full gap-1.5 px-3 py-2 flex-1 overflow-hidden"):
                with ui.row().classes("w-full items-center justify-between no-wrap"):
                    ui.label(f"Roll Log ({len(entries)}/{MAX_DICE_LOG_ENTRIES})").classes(
                        "text-[11px] font-semibold uppercase tracking-wider text-slate-400"
                    )
                    if entries:
                        def _clear_log() -> None:
                            state["log"] = []
                            _log_section.refresh()
                            _schedule_pref_save({"dice_log": []})

                        clr_btn = (
                            ui.button("Clear", on_click=_clear_log, color=None)
                            .props("flat dense no-caps size=xs")
                            .classes("text-slate-400 hover:text-rose-300 text-[11px]")
                        )
                        clr_btn.tooltip("Clear saved roll log")

                with ui.column().classes("w-full gap-1.5 overflow-y-auto pr-0.5").style("max-height: 265px;"):
                    if not entries:
                        ui.label("No rolls yet. Pick dice above and roll!").classes(
                            "text-xs text-slate-500 italic py-4 text-center w-full"
                        )
                        return

                    for entry in entries:
                        _render_log_entry_card(entry)

        def _render_log_entry_card(entry: dict[str, Any]) -> None:
            mode = entry.get("mode", "standard")
            mode_label = entry.get("mode_label", "d20")
            mode_accent = {
                "standard": "#6366F1",
                "sra2": "#EC4899",
                "draw_steel": "#E11D48",
                "daggerheart": "#A855F7",
            }.get(mode, "#6366F1")

            with ui.column().classes("w-full gap-1 p-2 rounded-lg").style(
                f"background: rgba(30, 30, 48, 0.85); border: 1px solid rgba(148,163,184,0.14); "
                f"border-left: 3px solid {mode_accent};"
            ):
                # Top line: mode badge + formula + timestamp + Re-roll button
                with ui.row().classes("w-full items-center justify-between gap-1 no-wrap"):
                    with ui.row().classes("items-center gap-1.5 min-w-0 flex-1 no-wrap"):
                        ui.label(mode_label).classes(
                            "text-[10px] font-bold uppercase px-1.5 py-0.5 rounded shrink-0"
                        ).style(f"background: {mode_accent}33; color: #E2E8F0;")
                        ui.label(str(entry.get("formula", ""))).classes(
                            "text-[11px] font-mono text-slate-300 truncate"
                        ).tooltip(str(entry.get("formula", "")))

                    with ui.row().classes("items-center gap-0.5 shrink-0 no-wrap"):
                        ui.label(str(entry.get("timestamp", ""))).classes("text-[10px] text-slate-500 font-mono")
                        rr_btn = (
                            ui.button(
                                icon="refresh",
                                on_click=lambda e=entry: _record_roll(reroll_entry(e)),
                                color=None,
                            )
                            .props('flat round dense size=xs aria-label="Re-roll"')
                            .classes("text-slate-400 hover:text-indigo-300")
                        )
                        rr_btn.tooltip("Re-roll this exact roll")

                # Headline result + badges
                with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                    ui.label(str(entry.get("headline", ""))).classes(
                        "text-base font-bold font-mono text-white leading-tight"
                    )
                    for b in entry.get("badges") or []:
                        tone = b.get("tone", "muted")
                        style_str = _BADGE_STYLES.get(tone, _BADGE_STYLES["muted"])
                        ui.label(str(b.get("label", ""))).classes(
                            "text-[10px] font-semibold px-1.5 py-0.5 rounded-full leading-tight"
                        ).style(style_str)

                # Individual rolled dice breakdown
                _render_entry_dice_strip(entry)

        def _render_entry_dice_strip(entry: dict[str, Any]) -> None:
            mode = entry.get("mode", "standard")
            if mode == "standard":
                terms = entry.get("terms") or []
                with ui.row().classes("w-full items-center gap-1 flex-wrap"):
                    for idx, term in enumerate(terms):
                        sign = int(term.get("sign", 1))
                        if idx > 0 or sign < 0:
                            ui.label("-" if sign < 0 else "+").classes("text-xs font-mono text-slate-500")
                        if term.get("kind") == "flat":
                            ui.label(str(term.get("value", 0))).classes(
                                "dice-roll-chip text-slate-300"
                            ).style("background: rgba(51,65,85,0.5);")
                        else:
                            ui.label(f"{term.get('expr', '')}:").classes("text-[10px] font-mono text-slate-400")
                            for d in term.get("rolls") or []:
                                val = d.get("value")
                                kept = bool(d.get("kept", True))
                                is_max = bool(d.get("is_max"))
                                is_min = bool(d.get("is_min"))
                                is_crit = bool(d.get("is_crit"))
                                if not kept:
                                    st = "background: rgba(51,65,85,0.35); color: #64748B; text-decoration: line-through;"
                                elif is_crit and not is_max:
                                    st = "background: rgba(245,158,11,0.28); color: #FDE68A; border: 1.5px solid #F59E0B;"
                                elif is_max:
                                    st = "background: rgba(16,185,129,0.22); color: #6EE7B7; border: 1px solid rgba(16,185,129,0.55);"
                                elif is_min:
                                    st = "background: rgba(239,68,68,0.22); color: #FCA5A5; border: 1px solid rgba(239,68,68,0.5);"
                                else:
                                    st = "background: rgba(71,85,105,0.45); color: #E2E8F0;"
                                ui.label(str(val)).classes("dice-roll-chip").style(st)

            elif mode == "sra2":
                with ui.row().classes("w-full items-center gap-1 flex-wrap"):
                    for d in entry.get("normal_dice") or []:
                        val = d.get("value")
                        is_hit = bool(d.get("is_hit"))
                        st = (
                            "background: rgba(16,185,129,0.25); color: #6EE7B7; border: 1px solid rgba(16,185,129,0.55);"
                            if is_hit
                            else "background: rgba(51,65,85,0.45); color: #94A3B8;"
                        )
                        ui.label(str(val)).classes("dice-roll-chip").style(st).tooltip(
                            "Normal d6 — Hit (+1)" if is_hit else "Normal d6 — Miss"
                        )
                    for d in entry.get("risk_dice") or []:
                        val = d.get("value")
                        is_hit = bool(d.get("is_hit"))
                        is_one = bool(d.get("is_one"))
                        canceled = bool(d.get("canceled"))
                        if is_hit:
                            st = "background: rgba(245,158,11,0.28); color: #FDE68A; border: 1.5px solid #F59E0B;"
                            txt = f"{val}×2"
                            tip = "Risk Die — Double Hit (+2 hits)"
                        elif is_one and canceled:
                            st = "background: rgba(6,182,212,0.16); color: #67E8F9; border: 1px dashed #22D3EE; text-decoration: line-through;"
                            txt = "1"
                            tip = "Risk Die 1 — Canceled by Risk Reduction (RR)"
                        elif is_one:
                            st = "background: rgba(239,68,68,0.32); color: #FCA5A5; border: 1.5px solid #EF4444;"
                            txt = "1!"
                            tip = "Risk Die 1 — Glitch!"
                        else:
                            st = "background: rgba(120,53,15,0.3); color: #FCD34D; border: 1px solid rgba(245,158,11,0.45);"
                            txt = str(val)
                            tip = "Risk Die — Miss"
                        ui.label(txt).classes("dice-roll-chip").style(st).tooltip(tip)
                footnote = entry.get("footnote")
                if footnote:
                    ui.label(str(footnote)).classes("text-[10px] text-slate-400 italic")

            elif mode == "draw_steel":
                dice_vals = entry.get("dice") or []
                is_crit = bool(entry.get("is_crit"))
                mod = int(entry.get("modifier", 0))
                edge_bonus = int(entry.get("edge_bonus", 0))
                with ui.row().classes("w-full items-center gap-1 flex-wrap"):
                    for v in dice_vals:
                        st = (
                            "background: rgba(245,158,11,0.28); color: #FDE68A; border: 1.5px solid #F59E0B;"
                            if is_crit
                            else "background: rgba(225,29,72,0.2); color: #FDA4AF; border: 1px solid rgba(225,29,72,0.45);"
                        )
                        ui.label(str(v)).classes("dice-roll-chip").style(st)
                    if entry.get("subkind") == "power":
                        nat = entry.get("natural_sum", sum(dice_vals))
                        ui.label(f"(nat {nat})").classes("text-[10px] font-mono text-slate-400")
                        if mod != 0:
                            ui.label(f"{'+' if mod > 0 else ''}{mod}").classes("text-[11px] font-mono text-slate-300")
                        if edge_bonus != 0:
                            ui.label(f"{'+' if edge_bonus > 0 else ''}{edge_bonus} edge/bane").classes(
                                "text-[10px] font-mono text-teal-300" if edge_bonus > 0 else "text-[10px] font-mono text-rose-300"
                            )

            elif mode == "daggerheart":
                with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
                    if entry.get("subkind") == "gm_d20":
                        for d in entry.get("rolls") or []:
                            val = d.get("value")
                            kept = bool(d.get("kept", True))
                            st = (
                                "background: rgba(51,65,85,0.35); color: #64748B; text-decoration: line-through;"
                                if not kept
                                else "background: rgba(168,85,247,0.24); color: #E9D5FF; border: 1px solid rgba(168,85,247,0.55);"
                            )
                            ui.label(str(val)).classes("dice-roll-chip").style(st)
                    else:
                        hope = entry.get("hope")
                        fear = entry.get("fear")
                        ui.label(f"Hope {hope}").classes("dice-roll-chip").style(
                            "background: rgba(245,158,11,0.24); color: #FDE68A; border: 1px solid rgba(245,158,11,0.6);"
                        )
                        ui.label(f"Fear {fear}").classes("dice-roll-chip").style(
                            "background: rgba(147,51,234,0.28); color: #E9D5FF; border: 1px solid rgba(168,85,247,0.6);"
                        )
                        adv_die = entry.get("adv_die")
                        adv_signed = int(entry.get("adv_signed", 0))
                        if adv_die is not None:
                            is_pos = adv_signed > 0
                            ui.label(f"{'+' if is_pos else '-'}{adv_die} d6").classes("dice-roll-chip").style(
                                "background: rgba(16,185,129,0.22); color: #6EE7B7; border: 1px solid rgba(16,185,129,0.5);"
                                if is_pos
                                else "background: rgba(239,68,68,0.22); color: #FCA5A5; border: 1px solid rgba(239,68,68,0.5);"
                            )
                    mod = int(entry.get("modifier", 0))
                    if mod != 0:
                        ui.label(f"{'+' if mod > 0 else ''}{mod} mod").classes("text-[11px] font-mono text-slate-300")

        _tray_shell()

    def _set_open(is_open: bool) -> None:
        state["open"] = is_open
        _tray_shell.refresh()
        if is_open:
            trigger_btn.classes(add="text-indigo-300", remove="text-slate-300")
        else:
            trigger_btn.classes(add="text-slate-300", remove="text-indigo-300")

    trigger_btn.on_click(lambda: _set_open(not state["open"]))
