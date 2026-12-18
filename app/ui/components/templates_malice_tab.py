"""
AI Helper Docstring
Purpose: NiceGUI component rendering the `Templates & Malice` tab on `/creatures`. Lets GMs browse all 156 seeded 5e-family Monster Templates / UM5 Adversary Traits (with System, Category, and search filters plus numeric modifier badges) and all 64 Draw Steel Malice Feature sets (Basic Malice + 63 monster families) with structured Malice cost cards.
Interactions:
- `app.services.stat_block_library`: `list_monster_templates`, `list_draw_steel_malice_sets`.
- `app.services.library_browser_service`: `filter_templates`, `filter_malice_sets`.
- `app.ui.pages.creatures`: mounts this as Tab 3 (`Templates & Malice`).
"""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import FIVE_E_CATALOG_STYLES, short_label_for_style
from app.services.library_browser_service import filter_malice_sets, filter_templates
from app.services.session import service_session
from app.services.stat_block_library import list_draw_steel_malice_sets, list_monster_templates
from app.ui.components.sheet.helpers import render_markdown
from app.user_context import UserContext

_PAGE_SIZE = 50


def build_templates_malice_tab(user: UserContext) -> Callable[[], None]:
    """Mount the Templates & Malice browser tab and return an `ensure_loaded()` coroutine."""
    state: dict = {
        "mode": "templates",   # "templates" | "malice"
        "loaded": False,
        "loading": False,
        "templates": [],
        "malice_sets": [],
        "tpl_system": "__all__",
        "tpl_category": "__all__",
        "search": "",
        "limit": _PAGE_SIZE,
        "expanded": set(),
    }

    async def _ensure_loaded() -> None:
        if state["loaded"] or state["loading"]:
            return
        state["loading"] = True
        _results.refresh()
        async with service_session() as session:
            tpls = await list_monster_templates(session, FIVE_E_CATALOG_STYLES, owner_id=user.id)
            malice = await list_draw_steel_malice_sets(session, owner_id=user.id)
        state["templates"] = tpls
        state["malice_sets"] = malice
        state["loaded"] = True
        state["loading"] = False
        _filter_bar.refresh()
        _results.refresh()

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center justify-between gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            def _switch_mode(e) -> None:
                state["mode"] = str(e.value or "templates")
                state["limit"] = _PAGE_SIZE
                state["expanded"].clear()
                _filter_bar.refresh()
                _results.refresh()

            ui.toggle(
                options={
                    "templates": "5e / A5e / UM5 Templates & Traits",
                    "malice": "Draw Steel Malice Features",
                },
                value=state["mode"],
                on_change=_switch_mode,
            ).props("dense unelevated no-caps")

            search_in = ui.input(
                placeholder="Search name, category, family, or rules text…",
                value=state["search"],
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")
            search_in.on_value_change(
                lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", _PAGE_SIZE),
                    _results.refresh(),
                )
            )

        @ui.refreshable
        def _filter_bar() -> None:
            if not state["loaded"] or state["mode"] != "templates":
                return
            tpls = state["templates"]
            present_sys = {t["source_system"] for t in tpls}
            sys_opts = {"__all__": f"All Systems ({len(tpls)})"}
            for s in FIVE_E_CATALOG_STYLES:
                if s.value in present_sys:
                    cnt = sum(1 for t in tpls if t["source_system"] == s.value)
                    sys_opts[s.value] = f"{short_label_for_style(s)} ({cnt})"
            cats = sorted({t["category"] for t in tpls if t.get("category")})
            cat_opts = {"__all__": "All Categories", **{c: c for c in cats}}

            with ui.row().classes(
                "w-full items-center gap-2 flex-wrap px-3 py-2 rounded-lg bg-[#141420] border border-slate-800/80"
            ):
                ui.select(
                    options=sys_opts,
                    value=state["tpl_system"] if state["tpl_system"] in sys_opts else "__all__",
                    label="Rule System",
                    on_change=lambda e: (
                        state.__setitem__("tpl_system", e.value or "__all__"),
                        state.__setitem__("limit", _PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense outlined dark options-dense").classes("w-52")

                ui.select(
                    options=cat_opts,
                    value=state["tpl_category"] if state["tpl_category"] in cat_opts else "__all__",
                    label="Category",
                    on_change=lambda e: (
                        state.__setitem__("tpl_category", e.value or "__all__"),
                        state.__setitem__("limit", _PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense outlined dark options-dense").classes("w-56")

        _filter_bar()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Templates & Malice…").classes("text-sm text-slate-400")
                return

            if state["mode"] == "templates":
                matches = filter_templates(
                    state["templates"],
                    search=state["search"],
                    source_system=state["tpl_system"],
                    category=state["tpl_category"],
                )
                shown = matches[: state["limit"]]
                ui.label(f"Showing {len(shown)} of {len(matches):,} templates / traits").classes(
                    "text-xs text-slate-400"
                )
                if not shown:
                    ui.label("No templates match your filters.").classes("text-sm text-slate-400 italic py-4")
                    return

                with ui.column().classes("w-full gap-2"):
                    for t in shown:
                        _render_template_card(t)

                if len(matches) > len(shown):
                    with ui.row().classes("w-full justify-center mt-2"):
                        ui.button(
                            f"Load more ({len(shown)} of {len(matches):,})",
                            icon="expand_more",
                            on_click=lambda: (state.__setitem__("limit", state["limit"] + _PAGE_SIZE), _results.refresh()),
                            color=None,
                        ).props("outline no-caps").classes("text-slate-300 border-slate-600")
            else:
                matches = filter_malice_sets(state["malice_sets"], search=state["search"])
                shown = matches[: state["limit"]]
                ui.label(f"Showing {len(shown)} of {len(matches):,} Draw Steel Malice feature sets").classes(
                    "text-xs text-slate-400"
                )
                if not shown:
                    ui.label("No Malice feature sets match your search.").classes("text-sm text-slate-400 italic py-4")
                    return

                with ui.column().classes("w-full gap-2"):
                    for m in shown:
                        _render_malice_card(m)

                if len(matches) > len(shown):
                    with ui.row().classes("w-full justify-center mt-2"):
                        ui.button(
                            f"Load more ({len(shown)} of {len(matches):,})",
                            icon="expand_more",
                            on_click=lambda: (state.__setitem__("limit", state["limit"] + _PAGE_SIZE), _results.refresh()),
                            color=None,
                        ).props("outline no-caps").classes("text-slate-300 border-slate-600")

        def _render_template_card(t: dict) -> None:
            key = f"tpl:{t['id']}"
            is_open = key in state["expanded"]

            def _toggle() -> None:
                if key in state["expanded"]:
                    state["expanded"].discard(key)
                else:
                    state["expanded"].add(key)
                _results.refresh()

            with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                        ui.label(t["name"]).classes("text-base font-bold text-white")
                        if t.get("category"):
                            ui.badge(t["category"], color="indigo-8")
                        if t.get("source_system"):
                            ui.badge(short_label_for_style(t["source_system"]), color="blue-grey-8")
                        # Modifier summary badges
                        if t.get("ac_delta"):
                            ui.badge(f"{t['ac_delta']:+d} AC", color="teal-9")
                        if t.get("hp_mult", 1) > 1:
                            ui.badge(f"×{t['hp_mult']} HP", color="amber-9")
                        if t.get("cr_delta"):
                            ui.badge(f"+{t['cr_delta']} CR", color="amber").props("text-color=black")
                        if t.get("set_monster_role"):
                            ui.badge(t["set_monster_role"].title(), color="deep-orange-8").props("outline")
                        if t.get("reference"):
                            ui.label(t["reference"]).classes("text-[11px] text-slate-500")

                if is_open:
                    ui.separator().classes("my-2")
                    defenses = []
                    if t.get("resistances"):
                        defenses.append(f"**Damage Resistances:** {t['resistances']}")
                    if t.get("immunities"):
                        defenses.append(f"**Damage Immunities:** {t['immunities']}")
                    if t.get("vulnerabilities"):
                        defenses.append(f"**Damage Vulnerabilities:** {t['vulnerabilities']}")
                    if t.get("condition_immunities"):
                        defenses.append(f"**Condition Immunities:** {t['condition_immunities']}")
                    body = "\n\n".join(defenses + ([t["body_md"]] if t.get("body_md") else []))
                    if body.strip():
                        render_markdown(body, classes="w-full px-2 py-1 text-slate-200")
                    else:
                        ui.label("(no detailed rules text)").classes("text-slate-500 italic text-xs")

        def _render_malice_card(m: dict) -> None:
            key = f"mal:{m['name']}"
            is_open = key in state["expanded"]
            feats = m.get("features") or []

            def _toggle() -> None:
                if key in state["expanded"]:
                    state["expanded"].discard(key)
                else:
                    state["expanded"].add(key)
                _results.refresh()

            with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                    with ui.row().classes("items-center gap-2 flex-wrap"):
                        ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                        ui.label(m["name"]).classes("text-base font-bold text-white")
                        ui.badge(m.get("monster_family") or "Draw Steel", color="rose-8")
                        ui.badge(f"{len(feats)} features", color="blue-grey-8").props("outline")
                        if m.get("reference"):
                            ui.label(m["reference"]).classes("text-[11px] text-slate-500")

                if is_open:
                    ui.separator().classes("my-2")
                    with ui.column().classes("w-full gap-2 px-1"):
                        for feat in feats:
                            if not isinstance(feat, dict):
                                continue
                            fname = feat.get("name") or "Malice Feature"
                            fcost = feat.get("cost")
                            ftext = feat.get("text") or feat.get("effect") or ""
                            with ui.card().classes("w-full p-2.5 bg-[#12121d] border border-rose-900/40"):
                                with ui.row().classes("items-center gap-2 mb-1"):
                                    ui.label(fname).classes("text-sm font-bold text-rose-200")
                                    if fcost is not None and str(fcost).strip():
                                        cost_lbl = str(fcost)
                                        if cost_lbl.isdigit():
                                            cost_lbl = f"{cost_lbl} Malice"
                                        ui.badge(cost_lbl, color="rose-9")
                                if ftext:
                                    render_markdown(str(ftext), classes="w-full text-xs text-slate-200")

        _results()

    return _ensure_loaded
