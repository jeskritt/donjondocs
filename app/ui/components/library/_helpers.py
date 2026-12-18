"""Shared UI helpers for `/library` System Library panels."""

from __future__ import annotations

from typing import Callable, Sequence

from nicegui import ui

from app.rule_systems import FIVE_E_CATALOG_STYLES, short_label_for_style
from app.services.library_browser_service import ALL_5E_KEY
from app.ui.theme import notify_success

PAGE_SIZE = 50


def copy_text_button(get_text: Callable[[], str], *, tooltip: str = "Copy text") -> None:
    """Render a compact icon button that copies formatted entry text to the clipboard."""

    def _copy() -> None:
        text = (get_text() or "").strip()
        if not text:
            return
        ui.clipboard.write(text)
        notify_success("Copied to clipboard")

    ui.button(icon="content_copy", on_click=_copy, color=None).props(
        "flat round dense size=xs"
    ).classes("text-slate-400 hover:text-white").tooltip(tooltip)


def sub_system_options_for(rows: Sequence, system_key: str, *, attr: str = "source") -> dict[str, str] | None:
    """Return a System sub-filter dict when viewing `All 5e Systems`, else None."""
    if system_key != ALL_5E_KEY:
        return None
    present = {getattr(r, attr, "") for r in rows}
    opts: dict[str, str] = {"__all__": "All 5e Systems"}
    for s in FIVE_E_CATALOG_STYLES:
        if s.value in present:
            opts[s.value] = short_label_for_style(s)
    return opts if len(opts) > 2 else None


def book_options_for(rows: Sequence, *, attr: str = "reference") -> dict[str, str]:
    books = sorted({(getattr(r, attr, None) or "").strip() for r in rows if (getattr(r, attr, None) or "").strip()})
    return {"__all__": f"All Books ({len(books)})" if books else "All Books", **{b: b for b in books}}
