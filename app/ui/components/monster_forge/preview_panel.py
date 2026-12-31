"""
AI Helper Docstring
Purpose: Sticky Right-Pane Preview & Live Forge of Foes CR Budget Meter for the 5e Monster Forge. Shows a 5-metric CR balance bar (AC, HP, Attack, Save DC, Est. DPR vs Forge of Foes baseline + Effective CR + hover tooltips), PHB Parchment / Dark / Raw Markdown live stat-block preview, 1/2-column switch, and a Forge of Foes CR 0–30 Quick Reference Table dialog with CC-BY 4.0 attribution.
Interactions:
- `app.services.monster_forge_engine`: `evaluate_monster_budget`, `render_blueprint_to_markdown`, `fmt_signed`.
- `app.services.monster_forge_data`: `FORGE_OF_FOES_CR_ROWS`, `CC_BY_ATTRIBUTION_TEXT`.
- `app.ui.components.sheet.helpers`: `render_markdown`.
"""

from __future__ import annotations

from typing import Any, Callable

from nicegui import ui

from app.schemas.monster_forge import BudgetMetric, MonsterBlueprint
from app.services.monster_forge_data import (
    CC_BY_ATTRIBUTION_TEXT,
    CREATURE_TYPE_TEMPLATES,
    FORGE_OF_FOES_CR_ROWS,
)
from app.services.monster_forge_engine import (
    accept_effective_cr,
    effective_target_dpr,
    evaluate_monster_budget,
    evaluate_power_budget,
    fmt_signed,
    format_encounter_context,
    has_custom_dials,
    render_blueprint_to_markdown,
    reset_difficulty_dials,
)
from app.ui.components.sheet.helpers import render_markdown
from app.ui.theme import DIALOG_CARD_STYLE, notify_success


def _metric_badge_color(status: str) -> str:
    """Return a valid Quasar palette color token for a CR budget metric status."""
    if status == "on_target":
        return "green-4"
    if status in ("high", "low"):
        return "amber-4"
    return "red-4"


def open_fof_reference_dialog(on_pick_cr: Callable[[str], None] | None = None) -> None:
    """Open the Forge of Foes CR 0–30 Quick Monster Stats Reference Table modal (CC-BY 4.0)."""
    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    with dlg, ui.card().classes("w-full max-w-4xl max-h-[85vh] overflow-hidden flex flex-col").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between mb-2"):
            with ui.column().classes("gap-0"):
                ui.label("Forge of Foes — Monster Statistics by Challenge Rating").classes("text-base font-bold text-white")
                ui.label(CC_BY_ATTRIBUTION_TEXT).classes("text-[11px] text-slate-400")
            ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense aria-label=Close").classes("text-slate-400")

        with ui.scroll_area().classes("w-full flex-1"):
            cols = [
                {"name": "cr", "label": "CR", "field": "cr", "align": "left"},
                {"name": "lvl", "label": "Eq. PC Lvl", "field": "lvl", "align": "center"},
                {"name": "ac_dc", "label": "AC / DC", "field": "ac_dc", "align": "center"},
                {"name": "hp", "label": "HP (Range)", "field": "hp", "align": "center"},
                {"name": "atk", "label": "Prof / Atk", "field": "atk", "align": "center"},
                {"name": "dpr", "label": "DPR", "field": "dpr", "align": "center"},
                {"name": "atks", "label": "Attacks", "field": "atks", "align": "center"},
                {"name": "dmg", "label": "Dmg / Atk", "field": "dmg", "align": "left"},
                {"name": "ex", "label": "Examples", "field": "ex", "align": "left"},
            ]
            table_rows = [
                {
                    "cr": r.cr,
                    "lvl": r.equiv_char_level,
                    "ac_dc": r.ac_dc,
                    "hp": f"{r.hp} ({r.hp_low}–{r.hp_high})",
                    "atk": f"+{r.proficient_bonus}",
                    "dpr": r.dpr,
                    "atks": r.attacks,
                    "dmg": f"{r.dmg_per_attack} ({r.dmg_dice_example})",
                    "ex": r.example_monsters,
                }
                for r in FORGE_OF_FOES_CR_ROWS
            ]
            tbl = ui.table(columns=cols, rows=table_rows, row_key="cr").props("dense flat dark bordered rows-per-page-options='[0]'").classes("w-full text-xs")
            if on_pick_cr is not None:
                tbl.on("rowClick", lambda e: (on_pick_cr(str(e.args[1]["cr"])), dlg.close()))
                ui.label("Tip: Click any CR row to apply that Challenge Rating to your monster.").classes("text-[11px] text-cyan-300 mt-2")
    dlg.open()


def open_design_guide_dialog(bp: MonsterBlueprint) -> None:
    """Open a clean, monster-aware Forge of Foes Monster Design Cheat Sheet modal."""
    p_budget = evaluate_power_budget(bp)
    dpr = effective_target_dpr(bp)
    with ui.context.client.content:
        dlg = ui.dialog()
        dlg.on("hide", lambda: dlg.delete() if not dlg.is_deleted else None)
    with dlg, ui.card().classes("w-full max-w-3xl max-h-[85vh] overflow-hidden flex flex-col").style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between mb-2"):
            with ui.column().classes("gap-0"):
                ui.label("Forge of Foes — Quick Monster Design Guide").classes("text-base font-bold text-white")
                ui.label(f"Tailored to {bp.name or 'your monster'} (CR {bp.cr} · {bp.creature_type} · {p_budget['tier']})").classes(
                    "text-[11px] text-amber-300"
                )
            ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense aria-label=Close").classes("text-slate-400")

        with ui.scroll_area().classes("w-full flex-1 pr-2"):
            with ui.column().classes("w-full gap-3"):
                # 1. How Many Powers?
                with ui.card().classes("w-full p-3 bg-[#151524] border border-slate-800"):
                    with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-1.5"):
                        ui.label("1. How Many Powers? (2–5 Round Rule)").classes("text-xs font-bold uppercase tracking-wider text-indigo-300")
                        ui.badge(f"Current: {p_budget['badge']}", color=p_budget["color"]).props("outline").classes("text-[10px]")
                    ui.label(
                        "Most monsters last 2–5 rounds in combat. Too many features muddle the monster's story and slow down play — "
                        "pick a few signature options and use them well."
                    ).classes("text-xs text-slate-300 mb-2")
                    with ui.grid(columns=3).classes("w-full gap-2"):
                        for tier_name, rec, note in (
                            ("Minion / Horde", "0–1 power", "Simple passive or triggered trait so groups stay fast."),
                            ("Standard", "1–2 powers", "1 signature power (≤ 3–4 total combat action choices)."),
                            ("Boss / Elite", "2–3 powers", "2–3 distinct powers plus Legendary & Lair Actions."),
                        ):
                            is_cur = p_budget["tier"] == tier_name
                            cls = "border-amber-400/60 bg-amber-950/20" if is_cur else "border-slate-800 bg-[#11111d]"
                            with ui.column().classes(f"p-2 rounded border {cls} gap-0.5"):
                                ui.label(tier_name).classes("text-[11px] font-bold text-white")
                                ui.label(rec).classes("text-xs font-semibold text-amber-300")
                                ui.label(note).classes("text-[11px] text-slate-400 leading-snug")

                # 2. Action Economy, Bosses & Spellcasting
                with ui.grid(columns=2).classes("w-full gap-2"):
                    with ui.card().classes("w-full p-3 bg-[#151524] border border-slate-800"):
                        ui.label("2. Bosses, Legendary & Lair Actions").classes("text-xs font-bold uppercase tracking-wider text-purple-300 mb-1")
                        for bullet in (
                            "Best at CR 5+ (against Level 5+ parties with multiattack & save-or-suck spells).",
                            "Pair 1–3 Legendary Resistances with 3 Legendary Actions for off-turn pressure.",
                            "Keep Legendary Actions tied to the creature's body and Lair Actions tied to the environment.",
                            "Give minions/groups the same power across the squad so it's effortless to remember.",
                        ):
                            ui.label(f"• {bullet}").classes("text-[11px] text-slate-300 leading-snug")

                    with ui.card().classes("w-full p-3 bg-[#151524] border border-slate-800"):
                        ui.label(f"3. Spellcasting & Difficulty Dials (CR {bp.cr})").classes("text-xs font-bold uppercase tracking-wider text-cyan-300 mb-1")
                        for bullet in (
                            f"Spell Damage Targets: ~{dpr} dmg single-target, ~{max(1, dpr // 2)} dmg (2-target AoE), ~{max(1, dpr // 3)} dmg (3-target AoE).",
                            "Choose 2–4 combat spells you'll actually cast in 2–5 rounds + 1 CR-scaled spell attack.",
                            "Attacks: 1 big hit or 3 smaller strikes stay balanced as long as total DPR stays near target.",
                            "HP Dial: Halve or double HP (50%–200%) for weak/tough variants or adjust pacing mid-fight.",
                        ):
                            ui.label(f"• {bullet}").classes("text-[11px] text-slate-300 leading-snug")

                # 3. Creature Type Tendencies
                with ui.card().classes("w-full p-3 bg-[#151524] border border-slate-800"):
                    ui.label("4. Creature Type Tendencies").classes("text-xs font-bold uppercase tracking-wider text-emerald-300 mb-1.5")
                    with ui.grid(columns=2).classes("w-full gap-1.5"):
                        for c_type, spec in CREATURE_TYPE_TEMPLATES.items():
                            is_cur = c_type == bp.creature_type
                            cls = "border-emerald-400/60 bg-emerald-950/20" if is_cur else "border-slate-800/80 bg-[#11111d]"
                            with ui.column().classes(f"p-2 rounded border {cls} gap-0.5"):
                                ui.label(c_type + (" (Active)" if is_cur else "")).classes(
                                    "text-[11px] font-bold text-emerald-300" if is_cur else "text-[11px] font-bold text-white"
                                )
                                ui.label(str(spec.get("guidance") or "")).classes("text-[11px] text-slate-400 leading-snug")

                ui.label(CC_BY_ATTRIBUTION_TEXT).classes("text-[10px] text-slate-500")
    dlg.open()


def build_preview_panel(
    forge_state: dict[str, Any],
    on_pick_cr: Callable[[str], None],
) -> Callable[[], None]:
    """Mount the Sticky Right Preview & CR Budget Meter pane and return its refresh hook."""
    p_state: dict[str, Any] = {
        "view_mode": "phb",  # "phb" | "dark" | "raw"
    }

    @ui.refreshable
    def _preview_body() -> None:
        bp: MonsterBlueprint = forge_state["bp"]
        budget = evaluate_monster_budget(bp)
        md = render_blueprint_to_markdown(bp)
        forge_state["last_rendered_md"] = md

        # --- Live Forge of Foes CR Budget Card ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                with ui.row().classes("items-center gap-2 flex-wrap"):
                    ui.label("Forge of Foes CR Budget").classes("text-xs font-bold uppercase tracking-wider text-amber-300")
                    ui.badge(f"CR {budget.target_cr} ({budget.xp:,} XP)", color="amber").props("text-color=black").tooltip(
                        f"Equivalent single PC level: {budget.equiv_char_level} · "
                        f"{format_encounter_context(budget.target_cr)} · "
                        f"Examples: {budget.extra_meta.get('example_monsters', '')}"
                    )
                    if budget.summary_color in ("red", "rose"):
                        ui.badge(f"⚠ {budget.summary_tag}", color="red-6").props("text-color=white").classes("font-semibold").tooltip(
                            f"Out of target budget — Estimated Effective FoF CR: {budget.effective_cr}"
                        )
                    elif budget.summary_color == "amber":
                        ui.badge(budget.summary_tag, color="amber-4").props("outline").classes("bg-amber-950/40 font-semibold").tooltip(
                            f"Role / archetype trade-off — Estimated Effective FoF CR: {budget.effective_cr}"
                        )
                    else:
                        ui.badge(budget.summary_tag, color="green-4").props("outline").classes("bg-emerald-950/40 font-semibold").tooltip(
                            f"Estimated Effective FoF CR: {budget.effective_cr}"
                        )

                with ui.row().classes("items-center gap-1.5"):
                    ui.button(
                        "Guide",
                        icon="menu_book",
                        on_click=lambda: open_design_guide_dialog(bp),
                        color=None,
                    ).props("outline dense no-caps size=xs").classes("text-indigo-300 border-indigo-400/50").tooltip(
                        "Open Forge of Foes Quick Monster Design Guide (power counts, creature types, bosses & spell DPR)"
                    )
                    ui.button(
                        "CR Table",
                        icon="table_chart",
                        on_click=lambda: open_fof_reference_dialog(on_pick_cr),
                        color=None,
                    ).props("outline dense no-caps size=xs").classes("text-cyan-300 border-cyan-400/50").tooltip(
                        "Open Forge of Foes CR 0–30 Quick Monster Stats table"
                    )

            # 5 Live Metric Tiles
            metrics: tuple[tuple[BudgetMetric, str], ...] = (
                (budget.ac, str(budget.ac.actual)),
                (budget.hp, str(budget.hp.actual)),
                (budget.attack_bonus, fmt_signed(budget.attack_bonus.actual)),
                (budget.save_dc, str(budget.save_dc.actual)),
                (budget.dpr, str(budget.dpr.actual)),
            )
            with ui.grid(columns=5).classes("w-full gap-1.5"):
                for m, disp in metrics:
                    col = _metric_badge_color(m.status)
                    tgt_disp = fmt_signed(m.target) if m.label == "Attack" else str(m.target)
                    is_extreme = m.status in ("extreme_high", "extreme_low")
                    tile_cls = (
                        "border-red-500/60 bg-red-950/25"
                        if is_extreme
                        else ("border-amber-500/40 bg-amber-950/15" if m.status in ("high", "low") else "border-slate-800 bg-[#131320]")
                    )
                    with ui.column().classes(f"items-center p-1.5 rounded border {tile_cls} gap-0.5").tooltip(m.tooltip):
                        ui.label(m.label).classes("text-[10px] uppercase text-slate-400 font-semibold")
                        ui.label(disp).classes("text-sm font-bold text-white leading-tight")
                        ui.badge(f"tgt {tgt_disp}", color=col).props("outline").classes("text-[10px]")

            if budget.notes:
                for note in budget.notes:
                    ui.label(f"• {note}").classes("text-[11px] text-slate-400 mt-1")

            # Actionable recovery chips when tuned out of target CR budget
            show_set_cr = budget.summary_color in ("red", "rose") and budget.effective_cr != budget.target_cr
            show_reset = budget.summary_color in ("red", "rose") and has_custom_dials(bp)
            if show_set_cr or show_reset:
                with ui.row().classes("w-full items-center gap-2 flex-wrap mt-1.5"):
                    if show_set_cr:
                        def _accept_cr(eff_cr: str = budget.effective_cr) -> None:
                            accept_effective_cr(bp, eff_cr)
                            notify_success(f"Rescaled monster to CR {eff_cr} and synced baseline dials")
                            forge_state["refresh_all"]()

                        ui.button(
                            f"Set CR → {budget.effective_cr}",
                            icon="trending_up",
                            on_click=_accept_cr,
                            color=None,
                        ).props("outline dense no-caps size=xs").classes("text-red-300 border-red-400/60 px-2").tooltip(
                            f"Accept CR {budget.effective_cr} and reset dials/offsets so stats tune cleanly On Target"
                        )
                    if show_reset:
                        def _reset_dials() -> None:
                            reset_difficulty_dials(bp)
                            notify_success(f"Reset Difficulty Dials & offsets to CR {bp.cr} baseline")
                            forge_state["refresh_all"]()

                        ui.button(
                            "Reset Dials",
                            icon="restart_alt",
                            on_click=_reset_dials,
                            color=None,
                        ).props("flat dense no-caps size=xs").classes("text-slate-300 px-2").tooltip(
                            "Snap HP/DPR dials to 100% and clear AC/Atk/DC offsets"
                        )

        # --- Preview Mode Bar & Stat Block ---
        with ui.card().classes("w-full p-3 bg-[#181826] border border-slate-800 mt-2"):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2 mb-2"):
                ui.toggle(
                    options={"phb": "PHB Style", "dark": "Dark", "raw": "Markdown"},
                    value=p_state["view_mode"],
                    on_change=lambda e: (p_state.__setitem__("view_mode", str(e.value or "phb")), _preview_body.refresh()),
                ).props("dense unelevated no-caps size=sm")

                with ui.row().classes("items-center gap-2"):
                    if p_state["view_mode"] == "phb":
                        ui.toggle(
                            options={1: "1 Col", 2: "2 Col"},
                            value=bp.columns,
                            on_change=lambda e: (setattr(bp, "columns", int(e.value or 1)), _preview_body.refresh()),
                        ).props("dense unelevated size=sm")

                    async def _copy_md():
                        await ui.run_javascript(f"navigator.clipboard.writeText({md!r})")
                        notify_success("Copied stat-block Markdown to clipboard")

                    ui.button("Copy MD", icon="content_copy", on_click=_copy_md, color=None).props(
                        "outline dense no-caps size=xs"
                    ).classes("text-slate-300 border-slate-600")

            if p_state["view_mode"] == "raw":
                ui.code(md, language="markdown").classes("w-full text-xs max-h-[65vh] overflow-y-auto")
            elif p_state["view_mode"] == "phb":
                cls = "phb phb-cols-2" if bp.columns == 2 else "phb"
                render_markdown(md, classes=f"w-full px-2 py-1 rounded {cls}")
            else:
                render_markdown(md, classes="w-full px-3 py-2 text-gray-200")

            ui.label(CC_BY_ATTRIBUTION_TEXT).classes("text-[10px] text-slate-500 mt-2")

    _preview_body()
    return _preview_body.refresh
