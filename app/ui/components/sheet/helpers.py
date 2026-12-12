import re
from typing import Any

from nicegui import ui

from app.services.markdown_sanitize import sanitize_markdown_html

# Linear-time bare HTTP(S) URL matcher for markdown2's `link-patterns` extra:
# - Negative lookbehind skips URLs already inside HTML attributes (`href="..."`) or words.
# - Allows single-level balanced parentheses (e.g. Wikipedia links) without nested quantifiers.
# - Excludes trailing sentence punctuation (`.,;:!?`) from the link target.
_BARE_URL_RE = re.compile(
    r'(?<![="\'\w/])https?://[^\s<>"\'()\[\]]+'
    r'(?:\([^\s<>"\'()\[\]]+\)[^\s<>"\'()\[\]]*)*'
    r'(?<![.,;:!?])'
)

DEFAULT_MARKDOWN_EXTRAS: dict[str, Any] = {
    "fenced-code-blocks": None,
    "tables": None,
    "middle-word-em": False,
    "strike": None,
    "cuddled-lists": None,
    "link-patterns": [(_BARE_URL_RE, r"\g<0>")],
}

PLAIN_MARKDOWN_EXTRAS: dict[str, Any] = {
    **DEFAULT_MARKDOWN_EXTRAS,
    "break-on-newline": None,
}


_PROF_ICONS = {
    0: ("○", "text-gray-500"),
    1: ("½", "text-yellow-400"),
    2: ("●", "text-blue-400"),
    3: ("◉", "text-purple-400"),
}


def _fmt_bonus(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def render_pm_adjuster(
    on_delta,
    *,
    minus_tooltip: str | None = None,
    plus_tooltip: str | None = None,
):
    """Render minus/plus buttons that call on_delta(±1).

    on_delta is an async callable; clamping is the caller's job.
    """
    btn_m = ui.button(icon='remove', on_click=lambda: on_delta(-1)).props('flat round dense size=sm')
    btn_p = ui.button(icon='add',    on_click=lambda: on_delta(1)).props('flat round dense size=sm')
    if minus_tooltip:
        btn_m.tooltip(minus_tooltip)
    if plus_tooltip:
        btn_p.tooltip(plus_tooltip)


def render_markdown(
    text,
    *,
    classes: str = 'w-full px-2 py-1 text-gray-200',
    extras: list[str] | dict[str, Any] | None = None,
) -> None:
    """Render user-authored Markdown sanitized server-side via `nh3`.

    Blocks raw HTML injection (UI-redressing `<form>`/`<input>`/Tailwind
    overlays, external `<img>` beacons, and script tags) across all surfaces,
    including shared Public Creatures. Uses NiceGUI 4.2 dict-valued `extras`
    by default (`middle-word-em: False`, `strike`, `cuddled-lists`, and safe
    HTTP(S) `link-patterns` alongside `fenced-code-blocks` and `tables`).
    """
    if not text:
        return
    ui.markdown(
        str(text),
        extras=DEFAULT_MARKDOWN_EXTRAS if extras is None else extras,
        sanitize=sanitize_markdown_html,
    ).classes(classes)


def render_plain_markdown(
    text,
    *,
    classes: str = 'w-full text-sm text-gray-200 whitespace-normal',
) -> None:
    """Render a markdown description WITHOUT the PHB parchment typography.

    Ability/spell/maneuver/equipment descriptions should read like the rest of
    the dark UI regardless of the sheet's PHB-style toggle, so this deliberately
    never attaches the vendored `.phb` class (unlike notes.py/allies.py, which
    gate on it). Preserves single line breaks (`break-on-newline`) so compact
    key/value lines like `**Category:** ...\\n**Properties:** ...` stay readable.
    No-op for empty text so callers can pass an optional field directly.
    """
    if not text:
        return
    render_markdown(
        text,
        classes=classes,
        extras=PLAIN_MARKDOWN_EXTRAS,
    )


def render_detail_pairs(pairs) -> None:
    """Render a wrap-row of `Label: value` chips, skipping empty values.

    The shared "label: value" block for the expanded (extended) view on the
    spell, maneuver, and equipment list rows. `pairs` is an iterable of
    (label, value); a value of None/""/"—" is dropped so absent fields don't
    clutter the block. Callers pre-format non-string values (e.g. bool → Yes/No).
    """
    with ui.row().classes('w-full flex-wrap gap-x-4 gap-y-1'):
        for label, value in pairs:
            if value in (None, "", "—"):
                continue
            with ui.row().classes('items-baseline gap-1 no-wrap'):
                ui.label(f"{label}:").classes('text-gray-500 text-xs')
                ui.label(str(value)).classes('text-gray-300 text-xs')


def toggle_element_display(el) -> None:
    """Toggle an element's NiceGUI visibility without a server re-render.

    Backs the DOM-only expand/collapse of the description row on the spell,
    maneuver, and equipment lists — preserving flex layout on `ui.column`.
    """
    el.set_visibility(not el.visible)


def make_toggle_handler(is_editing, display_col, edit_col, edit_btn):
    def _toggle():
        is_editing[0] = not is_editing[0]
        display_col.set_visibility(not is_editing[0])
        edit_col.set_visibility(is_editing[0])
        edit_btn._props['icon'] = 'close' if is_editing[0] else 'edit'
        edit_btn.update()
    return _toggle


def _resolve_cs(state_or_cs):
    """Accept either the page `state` dict (fresh read) or a raw Character model."""
    return state_or_cs["cs"] if isinstance(state_or_cs, dict) else state_or_cs


def _render_ability_tracker(state_or_cs, ability_id: str, tracker: dict, _save):
    current = tracker.get("current", 0)
    maximum = tracker.get("maximum", 1)
    reset_on = tracker.get("reset_on", "long")

    async def _persist(*, new_current: int | None = None, delta: int | None = None):
        cur_cs = _resolve_cs(state_or_cs)
        has_id_match = any(getattr(a, "id", None) == ability_id for a in cur_cs.abilities)
        updated = []
        for a in cur_cs.abilities:
            d = a.model_dump()
            matched = (getattr(a, "id", None) == ability_id) if has_id_match else (a.name == ability_id)
            if matched and d.get("tracker"):
                mx = int(d["tracker"].get("maximum", maximum))
                if delta is not None:
                    live_cur = int(d["tracker"].get("current", 0))
                    d["tracker"]["current"] = max(0, min(mx, live_cur + delta))
                elif new_current is not None:
                    d["tracker"]["current"] = max(0, min(mx, int(new_current)))
            updated.append(d)
        await _save({"abilities": updated})

    with ui.row().classes('w-full items-center gap-2 mt-2'):
        ui.label(f"Uses ({current}/{maximum}, resets {reset_on})").classes('text-gray-400 text-xs')

    if maximum < 5:
        with ui.row().classes('gap-1 mt-1'):
            spent = maximum - current
            for i in range(maximum):
                is_spent = i < spent

                def _mk_handler():
                    async def _h(e):
                        await _persist(delta=-1 if e.value else 1)
                    return _h

                ui.checkbox(value=is_spent, on_change=_mk_handler()).props('dense')
    elif maximum < 10:
        async def _slider_change(e):
            await _persist(new_current=int(e.value))
        ui.slider(min=0, max=maximum, step=1, value=current, on_change=_slider_change).props('dense label').classes('w-full')
    else:
        async def _num_change(e):
            await _persist(new_current=int(e.value or 0))
        ui.number(label="Current", value=current, min=0, max=maximum, step=1, on_change=_num_change).props('dense').classes('w-32')


def _render_slot_checkboxes(state_or_cs, resource_id: str, cur_list: list[int],
                            max_list: list[int], magic_type: str, _save):
    from app.schemas.char_sheet_global import MagicType

    async def _toggle(level_idx: int, slot_idx: int, now_spent: bool):
        cur_cs = _resolve_cs(state_or_cs)
        has_id_match = any(getattr(mr, "id", None) == resource_id for mr in cur_cs.magic_resources)
        updated = []
        for mr in cur_cs.magic_resources:
            d = mr.model_dump()
            matched = (getattr(mr, "id", None) == resource_id) if has_id_match else (mr.name == resource_id)
            if matched and isinstance(d.get("current"), list):
                cur = list(d["current"])
                mx = d["maximum"][level_idx] if level_idx < len(d.get("maximum") or []) else 0
                cur_at = cur[level_idx] if level_idx < len(cur) else 0
                spent = max(0, mx - cur_at)
                spent = spent + 1 if now_spent else max(0, spent - 1)
                spent = min(spent, mx)
                while len(cur) <= level_idx:
                    cur.append(0)
                cur[level_idx] = mx - spent
                d["current"] = cur
            updated.append(d)
        await _save({"magic_resources": updated})

    is_perlevel = magic_type in (MagicType.PERLEVEL.value, MagicType.HACKING.value)

    for i, mx in enumerate(max_list):
        if mx <= 0:
            continue
        cur_at = cur_list[i] if i < len(cur_list) else 0
        spent = max(0, mx - cur_at)
        with ui.row().classes('items-center gap-1 mt-1'):
            if is_perlevel:
                ui.label(f"L{i + 1}").classes('text-gray-400 text-xs w-8 text-center')
            for slot_idx in range(mx):
                is_spent = slot_idx < spent

                def _mk_handler(li=i, si=slot_idx):
                    async def _h(e):
                        await _toggle(li, si, bool(e.value))
                    return _h

                ui.checkbox(value=is_spent, on_change=_mk_handler()).props('dense')
