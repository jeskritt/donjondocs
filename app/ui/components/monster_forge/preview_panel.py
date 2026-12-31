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
from app.services.monster_forge_data import CC_BY_ATTRIBUTION_TEXT, FORGE_OF_FOES_CR_ROWS
from app.services.monster_forge_engine import (
    evaluate_monster_budget,
    fmt_signed,
    render_blueprint_to_markdown,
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
                        f"Equivalent single PC level: {budget.equiv_char_level} · Examples: {budget.extra_meta.get('example_monsters', '')}"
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
