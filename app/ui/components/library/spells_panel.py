"""Spells / Vigor / Psionics / Hacks / Exploits browser panel for `/library`."""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import short_label_for_style
from app.services.global_items_service import (
    extract_spell_classes,
    extract_spell_levels,
    extract_spell_schools,
    list_spells,
    normalize_spell_level,
    spell_level_display_label,
)
from app.services.library_browser_service import (
    ALL_5E_KEY,
    filter_spells_for_browser,
    resolve_styles_for_key,
)
from app.services.session import service_session
from app.ui.components.library._helpers import (
    PAGE_SIZE,
    book_options_for,
    copy_text_button,
    sub_system_options_for,
)
from app.ui.components.sheet.helpers import render_markdown
from app.user_context import UserContext


def build_spells_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    """Mount the Spells browser tab panel and return `ensure_loaded()`."""
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "level": "__all__",
        "spell_class": "__all__",
        "school": "__all__",
        "rarity": "all",
        "conc_only": False,
        "ritual_only": False,
        "limit": PAGE_SIZE,
        "expanded": set(),
    }

    async def _ensure_loaded() -> None:
        if state["loaded"] or state["loading"]:
            return
        state["loading"] = True
        _results.refresh()
        styles = resolve_styles_for_key(system_key)
        async with service_session() as session:
            rows = list(await list_spells(session, styles, owner_id=user.id))
        state["rows"] = rows
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    def _spell_copy_text(r) -> str:
        norm_lv = normalize_spell_level(r.level)
        lv_lbl = spell_level_display_label(norm_lv) if norm_lv else ""
        hdr = f"{r.name} ({', '.join(x for x in (lv_lbl, r.school) if x)})"
        meta = [
            f"Casting Time: {r.casting_time}" if r.casting_time else "",
            f"Range: {r.range}" if r.range else "",
            f"Components: {r.components}" if r.components else "",
            f"Duration: {r.duration}" if r.duration else "",
            f"Classes: {r.classes}" if r.classes else "",
        ]
        return "\n".join([hdr, *[m for m in meta if m], "", r.description or ""]).strip()

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder="Search spell name, class, school, or effect…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

            ui.checkbox(
                "Concentration",
                value=state["conc_only"],
                on_change=lambda e: (
                    state.__setitem__("conc_only", bool(e.value)),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense").classes("text-xs text-slate-300")

            ui.checkbox(
                "Ritual",
                value=state["ritual_only"],
                on_change=lambda e: (
                    state.__setitem__("ritual_only", bool(e.value)),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense").classes("text-xs text-slate-300")

        @ui.refreshable
        def _filters() -> None:
            if not state["loaded"]:
                return
            rows = state["rows"]
            sub_sys_opts = sub_system_options_for(rows, system_key)
            book_opts = book_options_for(rows)
            level_opts = extract_spell_levels(rows)
            class_opts = extract_spell_classes(rows)
            school_opts = extract_spell_schools(rows)
            has_rare = any(bool(getattr(r, "rare", False)) for r in rows)

            with ui.row().classes(
                "w-full items-center gap-2 flex-wrap px-3 py-2 rounded-lg bg-[#141420] border border-slate-800/80"
            ):
                if sub_sys_opts:
                    ui.select(
                        options=sub_sys_opts,
                        value=state["sub_system"],
                        label="System",
                        on_change=lambda e: (
                            state.__setitem__("sub_system", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                if len(book_opts) > 2:
                    ui.select(
                        options=book_opts,
                        value=state["book"] if state["book"] in book_opts else "__all__",
                        label="Source Book",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("book", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("min-w-[190px]")

                if len(level_opts) > 2:
                    ui.select(
                        options=level_opts,
                        value=state["level"] if state["level"] in level_opts else "__all__",
                        label="Level",
                        on_change=lambda e: (
                            state.__setitem__("level", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-36")

                if len(class_opts) > 2:
                    ui.select(
                        options=class_opts,
                        value=state["spell_class"] if state["spell_class"] in class_opts else "__all__",
                        label="Class",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("spell_class", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                if len(school_opts) > 2:
                    ui.select(
                        options=school_opts,
                        value=state["school"] if state["school"] in school_opts else "__all__",
                        label="School",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("school", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

                if has_rare:
                    ui.select(
                        options={"all": "All Spells", "standard": "Standard Only", "rare": "Rare Only"},
                        value=state["rarity"],
                        label="Rarity",
                        on_change=lambda e: (
                            state.__setitem__("rarity", e.value or "all"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-40")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Spells…").classes("text-sm text-slate-400")
                return

            matches = filter_spells_for_browser(
                state["rows"],
                search=state["search"],
                source_system=state["sub_system"],
                book=state["book"],
                level=state["level"],
                spell_class=state["spell_class"],
                school=state["school"],
                rarity=state["rarity"],
                concentration_only=state["conc_only"],
                ritual_only=state["ritual_only"],
            )
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            ui.label(f"Showing {len(shown)} of {len(matches):,} matching spells").classes("text-xs text-slate-400")
            if not shown:
                ui.label("No spells match your current filters.").classes("text-sm text-slate-400 italic py-4")
                return

            with ui.column().classes("w-full gap-2"):
                for r in shown:
                    is_open = r.id in state["expanded"]

                    def _toggle(rid=r.id) -> None:
                        if rid in state["expanded"]:
                            state["expanded"].discard(rid)
                        else:
                            state["expanded"].add(rid)
                        _results.refresh()

                    norm_lv = normalize_spell_level(r.level)
                    lv_lbl = spell_level_display_label(norm_lv) if norm_lv else ""

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if lv_lbl:
                                    ui.badge(lv_lbl, color="indigo-8")
                                if r.school:
                                    ui.badge(r.school, color="purple-9")
                                if bool(getattr(r, "rare", False)):
                                    ui.badge("Rare", color="amber").props("text-color=black")
                                if r.concentration:
                                    ui.badge("Conc.", color="teal-9").props("outline")
                                if r.ritual:
                                    ui.badge("Ritual", color="cyan-9").props("outline")
                                if r.owner_id:
                                    ui.badge("Custom", color="deep-purple-8").props("outline")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(lambda row=r: _spell_copy_text(row), tooltip="Copy spell text")

                        if is_open:
                            ui.separator().classes("my-2")
                            meta_bits = []
                            if r.casting_time:
                                meta_bits.append(f"**Casting Time:** {r.casting_time}")
                            if r.range:
                                meta_bits.append(f"**Range:** {r.range}")
                            if r.components:
                                meta_bits.append(f"**Components:** {r.components}")
                            if r.duration:
                                meta_bits.append(f"**Duration:** {r.duration}")
                            if r.classes:
                                meta_bits.append(f"**Classes:** {r.classes}")
                            if meta_bits:
                                render_markdown(" · ".join(meta_bits), classes="w-full text-xs text-slate-300 px-1 mb-1")
                            if (r.description or "").strip():
                                render_markdown(r.description, classes="w-full text-sm text-slate-200 px-1")

            if len(matches) > len(shown):
                with ui.row().classes("w-full justify-center mt-2"):
                    ui.button(
                        f"Load more ({len(shown)} of {len(matches):,})",
                        icon="expand_more",
                        on_click=lambda: (state.__setitem__("limit", state["limit"] + PAGE_SIZE), _results.refresh()),
                        color=None,
                    ).props("outline no-caps").classes("text-slate-300 border-slate-600")

        _results()

    return _ensure_loaded
