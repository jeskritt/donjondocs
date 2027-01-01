"""Character Options & Feats browser panel (Ladders, Archetypes, Feats, Epic Boons, Backgrounds) for `/library`."""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import short_label_for_style
from app.services.global_items_service import list_abilities
from app.services.library_browser_service import (
    ALL_5E_KEY,
    extract_req_class,
    filter_character_options,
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

OPTION_KIND_LABELS: dict[str, str] = {
    "__all__": "All Options",
    "heritage": "Heritages & Origins",
    "culture": "Cultures",
    "background": "Backgrounds",
    "ladder": "Ladders",
    "archetype": "Archetypes & Subclasses",
    "feat": "Feats & Boons",
    "feature": "Class Features",
}

OPTION_CATEGORY_BADGE_COLORS: dict[str, str] = {
    "Heritage": "green-9",
    "Birth": "green-9",
    "Species": "green-9",
    "Race": "green-9",
    "Origin": "green-9",
    "Genome": "green-9",
    "Genome (Engineered)": "light-green-9",
    "Paragon Gift": "light-green-9",
    "Culture": "cyan-9",
    "Background": "blue-grey-8",
    "Apex Background": "purple-9",
    "Normal Ladder": "indigo-8",
    "Supernatural Ladder": "deep-purple-8",
    "Archetype": "teal-8",
    "Subclass": "teal-8",
    "Prestige Class": "teal-9",
    "Feat": "amber-9",
    "Origin Feat": "amber-8",
    "General Feat": "amber-9",
    "Fighting Style Feat": "orange-9",
    "Synergy Feat": "deep-orange-9",
    "Martial Knack": "deep-orange-8",
    "Teamwork Feat": "cyan-9",
    "Epic Boon": "pink-9",
    "Genetic Enhancement": "deep-purple-8",
    "Class Feature": "light-blue-9",
    "Eldritch Invocation": "purple-8",
}


def build_options_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    """Mount the Character Options & Feats browser panel and return `ensure_loaded()`."""
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "option_kind": "__all__",
        "option_category": "__all__",
        "req_class": "__all__",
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
            rows = list(await list_abilities(session, styles, owner_id=user.id))
        state["rows"] = rows
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    def _copy_text(r, info: dict) -> str:
        hdr = f"{r.name} ({info['option_category']})"
        if info.get("requirement"):
            hdr += f" — Requirement: {info['requirement']}"
        return f"{hdr}\n\n{info.get('body_md') or r.description or ''}".strip()

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            search_inp = ui.input(
                placeholder="Search class features, archetypes, heritages, cultures, backgrounds, feats, or ladders…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _filters.refresh(),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[240px]")

        def _reset_filters() -> None:
            state["search"] = ""
            state["sub_system"] = "__all__"
            state["book"] = "__all__"
            state["option_kind"] = "__all__"
            state["option_category"] = "__all__"
            state["req_class"] = "__all__"
            state["limit"] = PAGE_SIZE
            search_inp.value = ""
            _filters.refresh()
            _results.refresh()

        @ui.refreshable
        def _filters() -> None:
            if not state["loaded"]:
                return
            all_pairs = filter_character_options(state["rows"])
            all_opt_rows = [r for r, _ in all_pairs]
            sub_sys_opts = sub_system_options_for(all_opt_rows, system_key)

            # Scope Type counts, Classes, Categories, and Source Books to the selected System
            sys_pairs = (
                [p for p in all_pairs if (p[0].source or "") == state["sub_system"]]
                if state["sub_system"] != "__all__"
                else all_pairs
            )

            present_kinds = {info["option_kind"] for _, info in sys_pairs}
            kind_opts: dict[str, str] = {"__all__": f"All ({len(sys_pairs)})"}
            for k in ("heritage", "culture", "background", "ladder", "archetype", "feat", "feature"):
                if k in present_kinds:
                    cnt = sum(1 for _, inf in sys_pairs if inf["option_kind"] == k)
                    kind_opts[k] = f"{OPTION_KIND_LABELS[k]} ({cnt})"

            cur_kind = state["option_kind"] if state["option_kind"] in kind_opts else "__all__"
            if cur_kind != state["option_kind"]:
                state["option_kind"] = cur_kind

            kind_pairs = [
                p for p in sys_pairs
                if cur_kind == "__all__" or p[1]["option_kind"] == cur_kind
            ]
            book_opts = book_options_for([r for r, _ in kind_pairs])
            if state["book"] not in book_opts:
                state["book"] = "__all__"

            cats = sorted({info["option_category"] for _, info in kind_pairs})
            cat_opts = {"__all__": "All Categories", **{c: c for c in cats}}
            if state["option_category"] not in cat_opts:
                state["option_category"] = "__all__"

            req_classes = sorted({
                extract_req_class(info.get("requirement") or "")
                for _, info in sys_pairs
                if info["option_kind"] in {"archetype", "feature"} and extract_req_class(info.get("requirement") or "")
            })
            has_agnostic = any(
                info["option_kind"] == "archetype" and not (info.get("requirement") or "").strip()
                for _, info in sys_pairs
            )
            cls_opts: dict[str, str] = {"__all__": "All Classes"}
            if has_agnostic:
                cls_opts["__agnostic__"] = "Class-Agnostic (Any Class)"
            for c in req_classes:
                cls_opts[c] = c
            if state["req_class"] not in cls_opts:
                state["req_class"] = "__all__"

            has_active_filters = any([
                bool((state["search"] or "").strip()),
                state["sub_system"] != "__all__",
                state["book"] != "__all__",
                state["option_kind"] != "__all__",
                state["option_category"] != "__all__",
                state["req_class"] != "__all__",
            ])

            with ui.column().classes(
                "w-full gap-2 px-3 py-2.5 rounded-lg bg-[#141420] border border-slate-800/80"
            ):
                with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
                    ui.toggle(
                        options=kind_opts,
                        value=state["option_kind"],
                        on_change=lambda e: (
                            state.__setitem__("option_kind", e.value or "__all__"),
                            state.__setitem__("option_category", "__all__"),
                            state.__setitem__("req_class", "__all__")
                            if (e.value or "__all__") not in {"__all__", "archetype", "feature"}
                            else None,
                            state.__setitem__("limit", PAGE_SIZE),
                            _filters.refresh(),
                            _results.refresh(),
                        ),
                    ).props("dense unelevated no-caps")

                    if has_active_filters:
                        ui.button(
                            "Clear Filters",
                            icon="filter_alt_off",
                            on_click=_reset_filters,
                            color="grey-7",
                        ).props("flat dense no-caps").classes("text-xs text-slate-300")

                with ui.row().classes("w-full items-center gap-2 flex-wrap"):
                    if sub_sys_opts:
                        ui.select(
                            options=sub_sys_opts,
                            value=state["sub_system"],
                            label="System",
                            on_change=lambda e: (
                                state.__setitem__("sub_system", e.value or "__all__"),
                                state.__setitem__("book", "__all__"),
                                state.__setitem__("option_category", "__all__"),
                                state.__setitem__("req_class", "__all__"),
                                state.__setitem__("limit", PAGE_SIZE),
                                _filters.refresh(),
                                _results.refresh(),
                            ),
                        ).props("dense outlined dark options-dense").classes("w-44")

                    if len(cls_opts) > 1 and state["option_kind"] in {"__all__", "archetype", "feature"}:
                        ui.select(
                            options=cls_opts,
                            value=state["req_class"],
                            label="Class",
                            with_input=True,
                            on_change=lambda e: (
                                state.__setitem__("req_class", e.value or "__all__"),
                                state.__setitem__("limit", PAGE_SIZE),
                                _filters.refresh(),
                                _results.refresh(),
                            ),
                        ).props("dense outlined dark options-dense").classes("w-48")

                    if len(cat_opts) > 2:
                        ui.select(
                            options=cat_opts,
                            value=state["option_category"],
                            label="Category",
                            on_change=lambda e: (
                                state.__setitem__("option_category", e.value or "__all__"),
                                state.__setitem__("limit", PAGE_SIZE),
                                _filters.refresh(),
                                _results.refresh(),
                            ),
                        ).props("dense outlined dark options-dense").classes("w-48")

                    if len(book_opts) > 2:
                        ui.select(
                            options=book_opts,
                            value=state["book"],
                            label="Source Book",
                            with_input=True,
                            on_change=lambda e: (
                                state.__setitem__("book", e.value or "__all__"),
                                state.__setitem__("limit", PAGE_SIZE),
                                _filters.refresh(),
                                _results.refresh(),
                            ),
                        ).props("dense outlined dark options-dense").classes("min-w-[200px]")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Character Options…").classes("text-sm text-slate-400")
                return

            matches = filter_character_options(
                state["rows"],
                search=state["search"],
                source_system=state["sub_system"],
                source_book=state["book"],
                option_kind=state["option_kind"],
                option_category=state["option_category"],
                req_class=state["req_class"],
            )
            total = len(matches)
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            ui.label(f"Showing {len(shown)} of {total} character options").classes("text-xs text-slate-400")
            if not shown:
                ui.label("No character options match your filters.").classes("text-sm text-slate-400 italic py-4")
                return

            with ui.column().classes("w-full gap-2"):
                for r, info in shown:
                    is_open = r.id in state["expanded"]

                    def _toggle(rid=r.id) -> None:
                        if rid in state["expanded"]:
                            state["expanded"].discard(rid)
                        else:
                            state["expanded"].add(rid)
                        _results.refresh()

                    cat = info["option_category"]
                    badge_col = OPTION_CATEGORY_BADGE_COLORS.get(cat, "indigo-8")
                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                ui.badge(cat, color=badge_col)
                                if info.get("requirement"):
                                    ui.badge(info["requirement"], color="amber-4").props("outline")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(
                                    lambda row=r, inf=info: _copy_text(row, inf),
                                    tooltip="Copy entry",
                                )

                        if is_open:
                            ui.separator().classes("my-2")
                            render_markdown(info["body_md"], classes="w-full text-sm text-slate-200 px-1")

            if len(shown) < total:
                with ui.row().classes("w-full justify-center pt-2"):
                    ui.button(
                        f"Load More ({total - len(shown)} remaining)",
                        on_click=lambda: (state.__setitem__("limit", state["limit"] + PAGE_SIZE), _results.refresh()),
                        color="primary",
                    ).props("outline no-caps dense").classes("px-4")

        _results()

    return _ensure_loaded
