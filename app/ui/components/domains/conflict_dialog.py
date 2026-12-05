"""
AI Helper Docstring
Purpose: Side-by-side HTTP 409 Optimistic Concurrency Conflict resolution dialog for the Domains Tracker. Lets a collaborator inspect their unsaved draft next to the latest saved version (showing who saved it) and choose either Reload Theirs or Force Overwrite With Mine.
Interactions:
- `app.ui.components.domains.card_dialog`: opens this on card save `DomainConflictError`.
- `app.ui.components.domains.header_panel`: opens this on header save `DomainConflictError`.
"""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.ui.theme import DIALOG_CARD_STYLE


def open_conflict_dialog(
    *,
    subject_label: str,
    message: str,
    your_fields: list[tuple[str, str]],
    latest_fields: list[tuple[str, str]],
    your_markdown: str,
    latest_markdown: str,
    latest_version: int,
    latest_editor: str | None,
    on_reload: Callable[[], Awaitable[None]],
    on_overwrite: Callable[[int], Awaitable[None]],
) -> None:
    """Display a side-by-side merge/resolution dialog when a 409 version conflict occurs."""
    editor_text = latest_editor or "another collaborator"

    with nicegui_context.client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-4xl p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center gap-2"):
            ui.icon("warning_amber", size="md").classes("text-amber-400")
            with ui.column().classes("gap-0 flex-1"):
                ui.label(f"Edit Conflict — {subject_label}").classes(
                    "text-lg font-bold text-slate-100"
                )
                ui.label(
                    f"{message} (Latest is v{latest_version} by {editor_text}). "
                    "Review both versions below — you can copy text from theirs before choosing."
                ).classes("text-xs text-slate-400")

        ui.separator().classes("opacity-20")

        with ui.row().classes("w-full gap-4 flex-wrap items-stretch"):
            # Left: Your unsaved draft
            with ui.column().classes(
                "flex-1 min-w-[280px] p-3 rounded-lg bg-slate-900/80 border border-indigo-500/40 gap-2"
            ):
                ui.label("Your Unsaved Changes").classes(
                    "text-xs font-semibold uppercase tracking-wider text-indigo-300"
                )
                for label, val in your_fields:
                    with ui.row().classes("w-full justify-between text-xs gap-2"):
                        ui.label(f"{label}:").classes("text-slate-400")
                        ui.label(val or "—").classes("text-slate-200 font-medium text-right")
                ui.textarea(
                    label="Your Notes / Markdown",
                    value=your_markdown,
                ).props("outlined readonly autogrow").classes("w-full text-xs font-mono")

            # Right: Latest saved on server
            with ui.column().classes(
                "flex-1 min-w-[280px] p-3 rounded-lg bg-slate-900/80 border border-amber-500/40 gap-2"
            ):
                ui.label(f"Latest Saved (v{latest_version} by {editor_text})").classes(
                    "text-xs font-semibold uppercase tracking-wider text-amber-300"
                )
                for label, val in latest_fields:
                    with ui.row().classes("w-full justify-between text-xs gap-2"):
                        ui.label(f"{label}:").classes("text-slate-400")
                        ui.label(val or "—").classes("text-slate-200 font-medium text-right")
                ui.textarea(
                    label="Latest Notes / Markdown",
                    value=latest_markdown,
                ).props("outlined readonly autogrow").classes("w-full text-xs font-mono")

        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            async def _do_reload() -> None:
                dlg.close()
                await on_reload()

            async def _do_overwrite() -> None:
                dlg.close()
                await on_overwrite(latest_version)

            ui.button("Keep Theirs (Reload)", icon="sync", on_click=_do_reload, color=None).props(
                "outline no-caps"
            ).classes("text-slate-200 border-slate-600")
            ui.button(
                "Overwrite With Mine", icon="save", on_click=_do_overwrite, color=None
            ).props("unelevated no-caps").classes("bg-amber-600 text-white")

    dlg.open()
