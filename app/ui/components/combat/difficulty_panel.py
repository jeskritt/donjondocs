"""
AI Helper Docstring
Purpose: Compact, live Combat Difficulty Calculator card rendered inside Combat Tracker Setup Mode (`setup_view.py`). Displays color-coded difficulty badge, 5e cross-system calculator selector (defaulting to the encounter's system), visual threshold gauge, automatic PC-roster detection with inline custom party controls, Hidden Waves toggle, Forge of Foes optional Tier 3/4 scaling toggle, rulebook warning pills, and an expandable breakdown drawer with per-combatant `Auto | Party | Enemy | Exclude` overrides.
Interactions:
- `app.services.combat_difficulty`: pure calculation & system capability registry (`evaluate_encounter_difficulty`, `CALCULATOR_LABELS`, `supports_difficulty_calculator`, `is_shadowdark_style`).
- `app.ui.components.combat.setup_view`: mounts `render_difficulty_panel` below the Setup Action Toolbar.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import ui

from app.schemas.combat import (
    CalcInclusion,
    CombatEncounterState,
    DifficultyCalculatorId,
    EncounterDifficultyConfig,
)
from app.services.combat_conditions import is_daggerheart_style, is_draw_steel_style
from app.services.combat_difficulty import (
    CALCULATOR_LABELS,
    DifficultySeverity,
    evaluate_encounter_difficulty,
    format_cr_value,
    is_shadowdark_style,
    supports_difficulty_calculator,
)

SaveStateFn = Callable[[CombatEncounterState], Awaitable[None]]

_SEVERITY_BADGE: dict[DifficultySeverity, tuple[str, str]] = {
    "none": ("grey-8", "bg-slate-600"),
    "trivial": ("teal-9", "bg-teal-500"),
    "easy": ("emerald-8", "bg-emerald-500"),
    "medium": ("sky-8", "bg-sky-500"),
    "hard": ("orange-8", "bg-orange-500"),
    "deadly": ("red-8", "bg-red-500"),
    "impossible": ("deep-purple-9", "bg-fuchsia-600"),
}

_SEVERITY_BORDER: dict[DifficultySeverity, str] = {
    "none": "border-gray-800",
    "trivial": "border-teal-800/70",
    "easy": "border-emerald-800/70",
    "medium": "border-sky-800/70",
    "hard": "border-orange-700/80",
    "deadly": "border-red-700/80",
    "impossible": "border-fuchsia-700/90",
}

_INCLUSION_OPTIONS: dict[CalcInclusion, str] = {
    "auto": "Auto",
    "party": "Party",
    "enemy": "Enemy",
    "exclude": "Exclude",
}

_SIDE_CHIP: dict[str, tuple[str, str]] = {
    "party_pc": ("PC", "emerald-9"),
    "party_ally": ("Ally", "teal-9"),
    "enemy": ("Enemy", "red-9"),
    "hidden": ("Hidden", "grey-8"),
    "excluded": ("Skipped", "grey-9"),
}


def render_difficulty_panel(
    *,
    system_style: str,
    get_state: Callable[[], CombatEncounterState],
    save_state: SaveStateFn,
    on_edit_combatant: Callable[[str], None] | None = None,
) -> None:
    """Render the live Encounter Difficulty Calculator panel in Setup Mode (hidden if unsupported)."""
    if not supports_difficulty_calculator(system_style):
        return

    state = get_state()
    cfg: EncounterDifficultyConfig = state.difficulty or EncounterDifficultyConfig()
    assessment = evaluate_encounter_difficulty(state, system_style)
    if not assessment.supported or assessment.calculator_id is None:
        return

    shadowdark = is_shadowdark_style(system_style)
    draw_steel = is_draw_steel_style(system_style)
    daggerheart = is_daggerheart_style(system_style)
    badge_col, bar_cls = _SEVERITY_BADGE.get(assessment.severity, _SEVERITY_BADGE["none"])
    border_cls = _SEVERITY_BORDER.get(assessment.severity, "border-gray-800")

    async def _update_cfg(**updates) -> None:
        live = get_state()
        next_cfg = (live.difficulty or EncounterDifficultyConfig()).model_copy(update=updates)
        await save_state(live.model_copy(update={"difficulty": next_cfg}))

    async def _set_combatant_inclusion(cid: str, new_inc: CalcInclusion) -> None:
        live = get_state().model_copy(deep=True)
        for c in live.combatants:
            if c.id == cid:
                c.calc_inclusion = new_inc
                break
        await save_state(live)

    with ui.card().classes(f"w-full p-3 mb-3 border {border_cls} bg-slate-900/60"):
        # --- Row 1: Headline Difficulty Badge, Primary Metric, Calculator Selector, Details Button ---
        with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.icon("calculate", size="sm").classes("text-indigo-400")
                ui.label("Encounter Difficulty").classes("text-sm font-bold text-slate-200")
                ui.badge(assessment.difficulty_label, color=badge_col).classes(
                    "text-xs font-bold px-2 py-0.5 uppercase tracking-wide"
                )
                ui.label(assessment.primary_metric_label).classes(
                    "text-xs font-mono text-slate-300"
                )

            with ui.row().classes("items-center gap-2 flex-wrap"):
                if len(assessment.available_calculators) > 1:
                    calc_opts: dict[DifficultyCalculatorId, str] = {}
                    for cid in assessment.available_calculators:
                        lbl = CALCULATOR_LABELS[cid]
                        if cid == assessment.default_calculator_id:
                            lbl = f"{lbl} (Default)"
                        calc_opts[cid] = lbl

                    async def _on_calc_change(e) -> None:
                        val = e.value
                        if val == assessment.calculator_id:
                            return
                        # Store None when returning to the system default so future system switches follow.
                        next_val = None if val == assessment.default_calculator_id else val
                        await _update_cfg(calculator=next_val)

                    ui.select(
                        options=calc_opts,
                        value=assessment.calculator_id,
                        label="Calculator",
                        on_change=_on_calc_change,
                    ).props("dense outlined dark options-dense").classes("w-64 text-xs")
                else:
                    ui.badge(assessment.calculator_label, color="slate-8").props("outline").classes(
                        "text-[11px] text-slate-300"
                    )

                ui.button(
                    "Hide Breakdown" if cfg.show_breakdown else "Breakdown & Overrides",
                    icon="expand_less" if cfg.show_breakdown else "tune",
                    on_click=lambda: _update_cfg(show_breakdown=not cfg.show_breakdown),
                    color=None,
                ).props("flat dense no-caps size=sm").classes("text-indigo-300 text-xs")

        # --- Row 2: Visual Gauge + Threshold Ticks ---
        fill_pct = max(0.0, min(100.0, assessment.gauge_pct))
        with ui.element("div").classes("w-full h-2 rounded-full bg-slate-800 overflow-hidden mt-2 relative"):
            ui.element("div").classes(f"h-full {bar_cls} transition-all duration-200").style(
                f"width: {fill_pct:.1f}%"
            )

        if assessment.thresholds:
            with ui.row().classes("w-full items-center justify-between gap-2 mt-1.5 flex-wrap"):
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    for thr in assessment.thresholds:
                        val_txt = (
                            f"{int(round(thr.value)):,}"
                            if thr.unit in {"XP", "EV", "BP"}
                            else format_cr_value(thr.value)
                        )
                        cls = (
                            "text-[11px] font-mono text-white font-semibold"
                            if thr.reached
                            else "text-[11px] font-mono text-gray-500"
                        )
                        ui.label(f"{thr.label}: {val_txt} {thr.unit}").classes(cls)

                with ui.row().classes("items-center gap-3 flex-wrap"):
                    for k, v in assessment.secondary_metrics:
                        ui.label(f"{k}: {v}").classes("text-[11px] text-slate-400 font-mono")

        # --- Row 3: Party Source & Calculator Options ---
        with ui.row().classes(
            "w-full items-center justify-between gap-3 mt-2 pt-2 border-t border-slate-800/80 flex-wrap"
        ):
            with ui.row().classes("items-center gap-2 flex-wrap"):
                if assessment.party_source == "auto":
                    ui.badge(assessment.party_summary, color="emerald-9").props("outline").classes(
                        "text-[11px] font-mono text-emerald-300"
                    )
                    ui.button(
                        "Custom Party",
                        icon="edit",
                        on_click=lambda: _update_cfg(
                            party_mode="manual",
                            manual_party_size=max(1, len(assessment.party_levels) or cfg.manual_party_size),
                            manual_party_level=max(
                                0 if shadowdark else 1,
                                int(round(sum(assessment.party_levels) / len(assessment.party_levels)))
                                if assessment.party_levels
                                else cfg.manual_party_level,
                            ),
                        ),
                        color=None,
                    ).props("flat dense no-caps size=xs").classes("text-slate-400 text-[11px]").tooltip(
                        "Override roster PCs with a custom party size & level"
                    )
                else:
                    tag_lbl = "Custom Party:" if assessment.party_source == "manual" else "Party (no PCs in roster):"
                    ui.label(tag_lbl).classes("text-xs text-slate-300 font-medium")
                    sz_in = ui.number(
                        "PCs",
                        value=cfg.manual_party_size,
                        min=1,
                        max=20,
                        step=1,
                    ).props("dense outlined").classes("w-16 text-xs")
                    lv_in = ui.number(
                        "Level",
                        value=cfg.manual_party_level,
                        min=0 if shadowdark else 1,
                        max=10 if (shadowdark or draw_steel or daggerheart) else 20,
                        step=1,
                    ).props("dense outlined").classes("w-16 text-xs")

                    async def _commit_manual_party(_=None) -> None:
                        new_sz = max(1, min(20, int(sz_in.value or 4)))
                        min_lv = 0 if shadowdark else 1
                        max_lv = 10 if (shadowdark or draw_steel or daggerheart) else 20
                        new_lv = max(min_lv, min(max_lv, int(lv_in.value if lv_in.value is not None else 1)))
                        if new_sz == cfg.manual_party_size and new_lv == cfg.manual_party_level:
                            return
                        await _update_cfg(manual_party_size=new_sz, manual_party_level=new_lv)

                    sz_in.on("blur", _commit_manual_party)
                    sz_in.on("keydown.enter", _commit_manual_party)
                    lv_in.on("blur", _commit_manual_party)
                    lv_in.on("keydown.enter", _commit_manual_party)

                    if cfg.party_mode == "manual":
                        ui.button(
                            "Use Roster PCs",
                            icon="group",
                            on_click=lambda: _update_cfg(party_mode="auto"),
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-emerald-300 text-[11px]")

            with ui.row().classes("items-center gap-3 flex-wrap"):
                if daggerheart:
                    ui.checkbox(
                        "Easier (-1 BP)",
                        value=bool(cfg.dh_easier),
                        on_change=lambda e: _update_cfg(dh_easier=bool(e.value)),
                    ).props("dense").classes("text-xs text-emerald-300").tooltip(
                        "SRD p.37: -1 Battle Point for an easier or shorter fight"
                    )
                    ui.checkbox(
                        "Harder (+2 BP)",
                        value=bool(cfg.dh_harder),
                        on_change=lambda e: _update_cfg(dh_harder=bool(e.value)),
                    ).props("dense").classes("text-xs text-amber-300").tooltip(
                        "SRD p.37: +2 Battle Points for a harder or longer fight"
                    )
                    ui.checkbox(
                        "+1d4/+2 Dmg (-2 BP)",
                        value=bool(cfg.dh_damage_boost),
                        on_change=lambda e: _update_cfg(dh_damage_boost=bool(e.value)),
                    ).props("dense").classes("text-xs text-rose-300").tooltip(
                        "SRD p.37: -2 Battle Points if you add +1d4 or +2 to all adversary damage rolls"
                    )

                if draw_steel:
                    vic_in = ui.number(
                        "Avg Victories",
                        value=int(state.draw_steel.avg_victories or 0),
                        min=0,
                        max=30,
                        step=1,
                    ).props("dense outlined").classes("w-28 text-xs").tooltip(
                        "Every 2 average Victories adds +1 virtual hero to Party ES (and boosts Start Combat Malice)"
                    )

                    async def _commit_vic(_=None) -> None:
                        nv = max(0, min(30, int(vic_in.value or 0)))
                        live = get_state().model_copy(deep=True)
                        if live.draw_steel.avg_victories == nv:
                            return
                        live.draw_steel.avg_victories = nv
                        await save_state(live)

                    vic_in.on("blur", _commit_vic)
                    vic_in.on("keydown.enter", _commit_vic)

                if assessment.hidden_enemy_count > 0 or cfg.include_hidden:
                    hidden_suffix = (
                        f" (+{assessment.hidden_enemy_count})" if assessment.hidden_enemy_count > 0 else ""
                    )
                    ui.checkbox(
                        f"Include Hidden Waves{hidden_suffix}",
                        value=cfg.include_hidden,
                        on_change=lambda e: _update_cfg(include_hidden=bool(e.value)),
                    ).props("dense").classes("text-xs text-slate-300")

                if assessment.calculator_id == "forge_of_foes":
                    ui.checkbox(
                        "Tier 3/4 Scaling",
                        value=cfg.fof_tier_scaling,
                        on_change=lambda e: _update_cfg(fof_tier_scaling=bool(e.value)),
                    ).props("dense").classes("text-xs text-amber-200").tooltip(
                        "Optional Forge of Foes scaling: ×3/4 total levels for Lv 11–16, ×1 for Lv 17–20"
                    )

        # --- Row 4: Official Rule Warnings & Unrated Combatant Hints ---
        if assessment.warnings:
            with ui.column().classes("w-full gap-1 mt-2"):
                for msg in assessment.warnings:
                    with ui.row().classes(
                        "w-full items-center gap-1.5 px-2 py-1 rounded bg-amber-950/50 border border-amber-800/60"
                    ):
                        ui.icon("warning_amber", size="xs").classes("text-amber-400 shrink-0")
                        ui.label(msg).classes("text-[11px] text-amber-200")

        if assessment.unrated_enemy_names:
            noun = "LV" if shadowdark else "CR"
            shown = ", ".join(assessment.unrated_enemy_names[:5])
            if len(assessment.unrated_enemy_names) > 5:
                shown += f" (+{len(assessment.unrated_enemy_names) - 5} more)"
            with ui.row().classes("w-full items-center gap-1.5 mt-1.5"):
                ui.icon("info_outline", size="xs").classes("text-slate-400")
                ui.label(f"Enemies missing {noun} (not counted): {shown}").classes(
                    "text-[11px] text-slate-400 italic"
                )

        if assessment.unrated_pc_names and cfg.party_mode == "auto":
            shown_pcs = ", ".join(assessment.unrated_pc_names[:4])
            with ui.row().classes("w-full items-center gap-1.5 mt-1"):
                ui.icon("info_outline", size="xs").classes("text-slate-400")
                ui.label(f"Friendly combatants without Level/CR: {shown_pcs}").classes(
                    "text-[11px] text-slate-400 italic"
                )

        # --- Row 5: Expandable Breakdown & Per-Combatant Inclusion Overrides ---
        if cfg.show_breakdown:
            ui.separator().classes("my-2")
            with ui.row().classes("w-full items-center justify-between mb-1.5 flex-wrap gap-2"):
                ui.label("Combatant Breakdown & Difficulty Inclusion").classes(
                    "text-xs font-semibold uppercase tracking-wider text-indigo-300"
                )
                ui.label(
                    "Override any combatant to count as Party / Ally, Enemy, or Exclude (e.g. monsters fighting each other)."
                ).classes("text-[11px] text-gray-400")

            if not assessment.contributions:
                ui.label("Add combatants to see per-combatant contributions.").classes(
                    "text-xs text-gray-500 italic py-1"
                )
            else:
                with ui.column().classes("w-full gap-1"):
                    for row in assessment.contributions:
                        side_lbl, side_col = _SIDE_CHIP.get(row.resolved_side, ("—", "grey-8"))
                        with ui.row().classes(
                            "w-full items-center justify-between gap-2 px-2 py-1 rounded "
                            "bg-slate-950/60 border border-slate-800/80 flex-wrap"
                        ):
                            with ui.row().classes("items-center gap-1.5 flex-1 min-w-[180px] flex-wrap"):
                                ui.badge(side_lbl, color=side_col).classes("text-[10px] font-semibold")
                                ui.label(row.name).classes("text-xs font-semibold text-white")
                                ui.badge(row.raw_rating, color="slate-8").props("outline").classes(
                                    "text-[10px] font-mono text-slate-300"
                                )
                                if row.role != "standard":
                                    role_txt = (
                                        f"Heroic +{row.heroic_level}"
                                        if row.role == "heroic" and row.heroic_level > 0
                                        else row.role.title()
                                    )
                                    ui.badge(role_txt, color="amber-9").classes("text-[10px]")
                                if row.note:
                                    ui.label(row.note).classes("text-[11px] text-gray-400 italic")

                            with ui.row().classes("items-center gap-2 no-wrap"):
                                ui.label(row.effective_label).classes(
                                    "text-xs font-mono text-indigo-200 min-w-[72px] text-right"
                                )
                                ui.select(
                                    options=_INCLUSION_OPTIONS,
                                    value=row.calc_inclusion,
                                    on_change=lambda e, cid=row.combatant_id: _set_combatant_inclusion(
                                        cid, e.value
                                    ),
                                ).props("dense outlined dark options-dense").classes("w-24 text-[11px]").tooltip(
                                    "How this combatant counts in difficulty calculations"
                                )
                                if on_edit_combatant is not None:
                                    ui.button(
                                        icon="edit",
                                        on_click=lambda cid=row.combatant_id: on_edit_combatant(cid),
                                        color=None,
                                    ).props("flat round dense size=xs").classes("text-slate-400").tooltip(
                                        "Edit CR / Level / Role"
                                    )
