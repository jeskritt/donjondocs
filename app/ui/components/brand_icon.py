"""
AI Helper Docstring
Purpose: DonjonDocs brand mark — crenulated castle tower (donjon keep) SVG shared across the browser favicon (`app/static/donjon-tower.svg`), top navigation header, and login/register cards.
Interactions:
- `main.py`: passes `FAVICON_PATH` to `ui.run(..., favicon=FAVICON_PATH)`.
- `app.ui.components.header`, `app.ui.pages.{login, register}`: render the inline tower emblem via `render_brand_icon`.
"""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

FAVICON_PATH = Path(__file__).resolve().parent.parent.parent / "static" / "donjon-tower.svg"


def brand_icon_svg(size_px: int = 28) -> str:
    """Return a crisp, self-contained inline SVG of the DonjonDocs crenulated tower badge."""
    s = max(16, int(size_px))
    gid = f"dd-bg-{s}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" '
        f'width="{s}" height="{s}" class="shrink-0 block" role="img" aria-label="DonjonDocs">'
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0%" stop-color="#6366F1"/>'
        f'<stop offset="100%" stop-color="#4338CA"/>'
        f'</linearGradient></defs>'
        f'<rect x="1" y="1" width="30" height="30" rx="7" fill="url(#{gid})"/>'
        f'<path d="M6 6.5 H10 V10.5 H13.5 V6.5 H18.5 V10.5 H22 V6.5 H26 V14 '
        f'L23 16.8 V26 H18.5 V21.5 A2.5 2.5 0 0 0 13.5 21.5 V26 H9 V16.8 L6 14 Z" '
        f'fill="#F8FAFC"/>'
        f'<rect x="7.5" y="13.2" width="17" height="1.1" rx="0.5" fill="#4F46E5" opacity="0.35"/>'
        f'</svg>'
    )


def render_brand_icon(size_px: int = 28) -> ui.html:
    """Render the DonjonDocs crenulated tower SVG inline."""
    return ui.html(brand_icon_svg(size_px), sanitize=False).classes("inline-flex items-center")
