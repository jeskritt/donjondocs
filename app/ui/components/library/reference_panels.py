"""Shadow Amps (SRA2) and Classes / Destinies / Skills reference panels for `/library`."""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import short_label_for_style
from app.services.global_items_service import list_abilities
from app.services.library_browser_service import (
    ALL_5E_KEY,
    filter_shadow_amps,
    load_reference_bundle,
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


# ---------------------------------------------------------------------------
# Shadow Amps Panel (Shadowrun: Anarchy 2.0)
# ---------------------------------------------------------------------------


def build_shadow_amps_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "amp_type": "__all__",
        "rating": "__all__",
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

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder="Search Shadow Amps by name, type, or effect…",
                value=state["search"],
                on_change=lambda e: (state.__setitem__("search", e.value or ""), _results.refresh()),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

        @ui.refreshable
        def _filters() -> None:
            if not state["loaded"]:
                return
            pairs = filter_shadow_amps(state["rows"])
            types = sorted({str(info["amp_type"]) for _, info in pairs if info.get("amp_type")})
            type_opts = {"__all__": "All Amp Types", **{t: t for t in types}}
            ratings = sorted({int(info.get("rating", 0)) for _, info in pairs})
            rating_opts = {"__all__": "All Ratings", **{str(rv): f"Rating {rv}" for rv in ratings}}

            with ui.row().classes(
                "w-full items-center gap-2 flex-wrap px-3 py-2 rounded-lg bg-[#141420] border border-slate-800/80"
            ):
                ui.select(
                    options=type_opts,
                    value=state["amp_type"],
                    label="Amp Type",
                    on_change=lambda e: (state.__setitem__("amp_type", e.value or "__all__"), _results.refresh()),
                ).props("dense outlined dark options-dense").classes("w-48")
                ui.select(
                    options=rating_opts,
                    value=state["rating"],
                    label="Rating",
                    on_change=lambda e: (state.__setitem__("rating", e.value or "__all__"), _results.refresh()),
                ).props("dense outlined dark options-dense").classes("w-36")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Shadow Amps…").classes("text-sm text-slate-400")
                return

            matches = filter_shadow_amps(
                state["rows"],
                search=state["search"],
                amp_type=state["amp_type"],
                rating=state["rating"],
            )
            ui.label(f"Showing {len(matches)} Shadow Amps").classes("text-xs text-slate-400")
            if not matches:
                ui.label("No Shadow Amps match your filters.").classes("text-sm text-slate-400 italic py-4")
                return

            with ui.column().classes("w-full gap-2"):
                for r, info in matches:
                    is_open = r.id in state["expanded"]

                    def _toggle(rid=r.id) -> None:
                        if rid in state["expanded"]:
                            state["expanded"].discard(rid)
                        else:
                            state["expanded"].add(rid)
                        _results.refresh()

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                ui.badge(str(info["amp_type"]), color="pink-9")
                                ui.badge(f"Rating {info.get('rating', 1)}", color="indigo-8")
                                ess = float(info.get("essence_cost") or 0.0)
                                if ess > 0:
                                    ui.badge(f"Essence -{ess:g}", color="amber-9").props("outline")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(
                                    lambda row=r, inf=info: f"{row.name} ({inf['amp_type']}, Rating {inf.get('rating', 1)})\n{row.description or ''}".strip(),
                                    tooltip="Copy Shadow Amp",
                                )

                        if is_open:
                            ui.separator().classes("my-2")
                            if (r.description or "").strip():
                                render_markdown(r.description, classes="w-full text-sm text-slate-200 px-1")
                            effs = info.get("effects") or []
                            if effs:
                                md_bullets = "\n".join(f"- {ef}" for ef in effs)
                                render_markdown(md_bullets, classes="w-full text-xs text-slate-300 px-1 mt-1")

        _results()

    return _ensure_loaded


# ---------------------------------------------------------------------------
# Reference Panel (Classes, Destinies, Skills & Attributes)
# ---------------------------------------------------------------------------


def build_reference_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    state: dict = {
        "bundle": {"classes": [], "destinies": [], "skills": [], "attributes": []},
        "section": "classes",
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "expanded": set(),
    }

    async def _ensure_loaded() -> None:
        if state["loaded"] or state["loading"]:
            return
        state["loading"] = True
        _results.refresh()
        async with service_session() as session:
            bundle = await load_reference_bundle(session, system_key, user)
        state["bundle"] = bundle
        # Pick first populated section
        for sec in ("classes", "destinies", "skills", "attributes"):
            if bundle.get(sec):
                state["section"] = sec
                break
        state["loaded"] = True
        state["loading"] = False
        _section_bar.refresh()
        _results.refresh()

    with ui.column().classes("w-full gap-3"):
        @ui.refreshable
        def _section_bar() -> None:
            bundle = state["bundle"]
            opts: dict[str, str] = {}
            if bundle["classes"]:
                opts["classes"] = f"Classes ({len(bundle['classes'])})"
            if bundle["destinies"]:
                opts["destinies"] = f"Destinies ({len(bundle['destinies'])})"
            if bundle["skills"]:
                opts["skills"] = f"Skills ({len(bundle['skills'])})"
            if bundle["attributes"]:
                opts["attributes"] = f"Attributes ({len(bundle['attributes'])})"
            if not opts:
                return
            cur_rows = bundle.get(state["section"]) or []
            sub_sys_opts = sub_system_options_for(cur_rows, system_key)
            sys_rows = (
                [r for r in cur_rows if (getattr(r, "source", "") or "") == state["sub_system"]]
                if state["sub_system"] != "__all__"
                else cur_rows
            )
            book_opts = book_options_for(sys_rows)
            if state["book"] not in book_opts:
                state["book"] = "__all__"

            with ui.row().classes(
                "w-full items-center justify-between gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
            ):
                ui.toggle(
                    options=opts,
                    value=state["section"] if state["section"] in opts else next(iter(opts)),
                    on_change=lambda e: (
                        state.__setitem__("section", str(e.value)),
                        state.__setitem__("book", "__all__"),
                        state["expanded"].clear(),
                        _section_bar.refresh(),
                        _results.refresh(),
                    ),
                ).props("dense unelevated no-caps")

                with ui.row().classes("items-center gap-2 flex-wrap"):
                    if sub_sys_opts:
                        ui.select(
                            options=sub_sys_opts,
                            value=state["sub_system"],
                            label="System",
                            on_change=lambda e: (
                                state.__setitem__("sub_system", e.value or "__all__"),
                                state.__setitem__("book", "__all__"),
                                _section_bar.refresh(),
                                _results.refresh(),
                            ),
                        ).props("dense outlined dark options-dense").classes("w-44")
                    if len(book_opts) > 2:
                        ui.select(
                            options=book_opts,
                            value=state["book"],
                            label="Source Book",
                            on_change=lambda e: (
                                state.__setitem__("book", e.value or "__all__"),
                                _results.refresh(),
                            ),
                        ).props("dense outlined dark options-dense").classes("w-48")
                    ui.input(
                        placeholder="Filter by name or text…",
                        value=state["search"],
                        on_change=lambda e: (state.__setitem__("search", e.value or ""), _results.refresh()),
                    ).props("dense outlined dark clearable debounce=300").classes("w-56")

        _section_bar()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Reference Data…").classes("text-sm text-slate-400")
                return

            sec = state["section"]
            rows = state["bundle"].get(sec) or []
            if state["sub_system"] != "__all__":
                rows = [r for r in rows if (getattr(r, "source", "") or "") == state["sub_system"]]
            if state["book"] != "__all__":
                rows = [r for r in rows if (getattr(r, "reference", "") or "").strip() == state["book"]]
            q = (state["search"] or "").strip().lower()
            show_sys = system_key == ALL_5E_KEY

            if sec == "classes":
                filtered = [
                    r for r in rows
                    if not q or q in f"{r.name} {r.primary_ability or ''} {r.proficiencies or ''} {r.description or ''}".lower()
                ]
                ui.label(f"Showing {len(filtered)} classes").classes("text-xs text-slate-400")
                if not filtered:
                    ui.label("No classes match your filters.").classes("text-sm text-slate-400 italic py-4")
                    return
                with ui.column().classes("w-full gap-2"):
                    for r in filtered:
                        is_open = r.id in state["expanded"]

                        def _toggle(rid=r.id) -> None:
                            state["expanded"].discard(rid) if rid in state["expanded"] else state["expanded"].add(rid)
                            _results.refresh()

                        with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                            with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                                with ui.row().classes("items-center gap-2 flex-wrap"):
                                    ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                    ui.label(r.name).classes("text-base font-bold text-white")
                                    if r.hit_dice:
                                        ui.badge(f"HD {r.hit_dice}", color="red-9")
                                    if r.primary_ability:
                                        ui.badge(r.primary_ability, color="indigo-8")
                                    if show_sys and r.source:
                                        ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                    if r.reference:
                                        ui.label(r.reference).classes("text-[11px] text-slate-500")
                            if is_open:
                                ui.separator().classes("my-2")
                                bits = []
                                if r.saving_throws:
                                    bits.append(f"**Saving Throws:** {r.saving_throws}")
                                if r.proficiencies:
                                    bits.append(f"**Proficiencies:** {r.proficiencies}")
                                if bits:
                                    render_markdown(" · ".join(bits), classes="w-full text-xs text-slate-300 px-1 mb-1")
                                if (r.description or "").strip():
                                    render_markdown(r.description, classes="w-full text-sm text-slate-200 px-1")

            elif sec == "destinies":
                filtered = [
                    r for r in rows
                    if not q or q in f"{r.name} {r.description or ''} {r.src_inspiration or ''} {r.inspiration_feat or ''} {r.fullfillment or ''}".lower()
                ]
                with ui.column().classes("w-full gap-2"):
                    for r in filtered[:PAGE_SIZE]:
                        is_open = r.id in state["expanded"]

                        def _toggle(rid=r.id) -> None:
                            state["expanded"].discard(rid) if rid in state["expanded"] else state["expanded"].add(rid)
                            _results.refresh()

                        with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                            with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                                with ui.row().classes("items-center gap-2 flex-wrap"):
                                    ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                    ui.label(r.name).classes("text-base font-bold text-white")
                                    if show_sys and r.source:
                                        ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                    if r.reference:
                                        ui.label(r.reference).classes("text-[11px] text-slate-500")
                                with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                    copy_text_button(
                                        lambda row=r: f"{row.name}\n\n{row.description or ''}\n\nSource of Inspiration: {row.src_inspiration or ''}\nInspiration Feature: {row.inspiration_feat or ''}\nFulfillment Feature: {row.fullfillment or ''}".strip(),
                                        tooltip="Copy destiny",
                                    )
                            if is_open:
                                ui.separator().classes("my-2")
                                md_parts = []
                                if r.description:
                                    md_parts.append(r.description)
                                if r.src_inspiration:
                                    md_parts.append(f"**Source of Inspiration:** {r.src_inspiration}")
                                if r.inspiration_feat:
                                    md_parts.append(f"**Inspiration Feature:** {r.inspiration_feat}")
                                if r.fullfillment:
                                    md_parts.append(f"**Fulfillment Feature:** {r.fullfillment}")
                                render_markdown("\n\n".join(md_parts), classes="w-full text-sm text-slate-200 px-1")

            elif sec == "skills":
                filtered = [
                    r for r in rows
                    if not q or q in f"{r.name} {r.attribute or ''} {r.specialties or ''} {r.example_uses or ''}".lower()
                ]
                with ui.column().classes("w-full gap-2"):
                    for r in filtered[:PAGE_SIZE]:
                        with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if r.attribute:
                                    ui.badge(r.attribute, color="indigo-8")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")
                            if (r.specialties or "").strip():
                                ui.label(f"Specialties: {r.specialties}").classes("text-xs text-amber-300/90 mt-1")
                            if (r.example_uses or "").strip():
                                render_markdown(r.example_uses, classes="w-full text-xs text-slate-300 mt-1")

            elif sec == "attributes":
                filtered = [
                    r for r in rows
                    if not q or q in f"{r.name} {r.alias or ''} {r.description or ''}".lower()
                ]
                with ui.column().classes("w-full gap-2"):
                    for r in filtered:
                        with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                            with ui.row().classes("items-center gap-2"):
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if r.alias:
                                    ui.badge(r.alias, color="indigo-8")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                            if (r.description or "").strip():
                                render_markdown(r.description, classes="w-full text-xs text-slate-300 mt-1")

        _results()

    return _ensure_loaded
