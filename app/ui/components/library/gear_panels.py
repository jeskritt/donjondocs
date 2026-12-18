"""Granular gear browser panels for `/library`: Weapons, Armor, Magic Items, Cybernetics, and Items & Gear."""

from __future__ import annotations

from typing import Callable

from nicegui import ui

from app.rule_systems import short_label_for_style
from app.services.global_items_service import list_armor, list_items, list_weapons
from app.services.library_browser_service import (
    ALL_5E_KEY,
    ItemBucket,
    classify_item_bucket,
    extract_item_rarity,
    filter_armor,
    filter_items_bucket,
    filter_weapons,
    format_armor_detail_md,
    format_item_detail_md,
    format_weapon_detail_md,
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

_RARITY_ORDER = {"common": 0, "uncommon": 1, "rare": 2, "very rare": 3, "legendary": 4, "artifact": 5}
_RARITY_COLORS = {
    "common": "grey-8",
    "uncommon": "green-9",
    "rare": "blue-8",
    "very rare": "purple-8",
    "legendary": "amber-9",
    "artifact": "deep-orange-9",
}


# ---------------------------------------------------------------------------
# Weapons Panel
# ---------------------------------------------------------------------------


def build_weapons_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "weapon_type": "__all__",
        "damage_type": "__all__",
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
            rows = list(await list_weapons(session, styles, owner_id=user.id))
        state["rows"] = rows
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    def _copy_text(r) -> str:
        bits = [r.name]
        if r.type:
            bits.append(f"Type: {r.type}")
        if r.damage:
            bits.append(f"Damage: {r.damage} {r.damage_type or ''}".strip())
        if r.range and r.range not in {"-", "—"}:
            bits.append(f"Range: {r.range}")
        if r.value:
            bits.append(f"Cost: {r.value}")
        detail = format_weapon_detail_md(r)
        return "\n".join(bits + (["", detail] if detail else []))

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder="Search weapon name, damage, properties, or notes…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

        @ui.refreshable
        def _filters() -> None:
            if not state["loaded"]:
                return
            rows = state["rows"]
            sub_sys_opts = sub_system_options_for(rows, system_key)
            book_opts = book_options_for(rows)
            wtypes = sorted({(r.type or "").strip() for r in rows if (r.type or "").strip()})
            type_opts = {"__all__": "All Types", **{t: t for t in wtypes}}
            dtypes = sorted({(r.damage_type or "").strip() for r in rows if (r.damage_type or "").strip()})
            dmg_opts = {"__all__": "All Damage Types", **{d: d for d in dtypes}}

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

                if len(type_opts) > 2:
                    ui.select(
                        options=type_opts,
                        value=state["weapon_type"] if state["weapon_type"] in type_opts else "__all__",
                        label="Weapon Type",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("weapon_type", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("min-w-[180px]")

                if len(dmg_opts) > 2:
                    ui.select(
                        options=dmg_opts,
                        value=state["damage_type"] if state["damage_type"] in dmg_opts else "__all__",
                        label="Damage Type",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("damage_type", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-44")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Weapons…").classes("text-sm text-slate-400")
                return

            matches = filter_weapons(
                state["rows"],
                search=state["search"],
                source_system=state["sub_system"],
                source_book=state["book"],
                weapon_type=state["weapon_type"],
                damage_type=state["damage_type"],
            )
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            ui.label(f"Showing {len(shown)} of {len(matches):,} matching weapons").classes("text-xs text-slate-400")
            if not shown:
                ui.label("No weapons match your filters.").classes("text-sm text-slate-400 italic py-4")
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

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if r.damage:
                                    dmg_lbl = f"{r.damage} {r.damage_type or ''}".strip()
                                    ui.badge(dmg_lbl, color="rose-9")
                                if r.type:
                                    ui.badge(r.type, color="indigo-8")
                                if r.range and r.range not in {"-", "—"}:
                                    ui.badge(r.range, color="teal-9").props("outline")
                                if r.value and r.value not in {"-", "—"}:
                                    ui.label(r.value).classes("text-xs text-amber-300/90")
                                if r.owner_id:
                                    ui.badge("Custom", color="deep-purple-8").props("outline")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(lambda row=r: _copy_text(row), tooltip="Copy weapon stats")

                        if is_open:
                            ui.separator().classes("my-2")
                            meta = []
                            if r.weight and r.weight not in {"-", "—"}:
                                meta.append(f"**Weight:** {r.weight}")
                            if r.value and r.value not in {"-", "—"}:
                                meta.append(f"**Cost:** {r.value}")
                            if meta:
                                render_markdown(" · ".join(meta), classes="w-full text-xs text-slate-400 px-1 mb-1")
                            detail = format_weapon_detail_md(r)
                            if detail:
                                render_markdown(detail, classes="w-full text-sm text-slate-200 px-1")
                            else:
                                ui.label("(no additional weapon notes)").classes("text-xs text-slate-500 italic px-1")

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


# ---------------------------------------------------------------------------
# Armor Panel
# ---------------------------------------------------------------------------


def build_armor_panel(user: UserContext, system_key: str) -> Callable[[], None]:
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "armor_type": "__all__",
        "shield_only": False,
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
            rows = list(await list_armor(session, styles, owner_id=user.id))
        state["rows"] = rows
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    def _copy_text(r) -> str:
        bits = [r.name]
        if r.type:
            bits.append(f"Type: {r.type}")
        if r.armor_class:
            bits.append(f"AC / Thresholds: {r.armor_class}")
        if r.value:
            bits.append(f"Cost: {r.value}")
        detail = format_armor_detail_md(r)
        return "\n".join(bits + (["", detail] if detail else []))

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder="Search armor name, AC, properties, or notes…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

            ui.checkbox(
                "Shields only",
                value=state["shield_only"],
                on_change=lambda e: (
                    state.__setitem__("shield_only", bool(e.value)),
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
            atypes = sorted({(r.type or "").strip() for r in rows if (r.type or "").strip()})
            type_opts = {"__all__": "All Types", **{t: t for t in atypes}}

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

                if len(type_opts) > 2:
                    ui.select(
                        options=type_opts,
                        value=state["armor_type"] if state["armor_type"] in type_opts else "__all__",
                        label="Armor Type",
                        on_change=lambda e: (
                            state.__setitem__("armor_type", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("w-44")

        _filters()

        @ui.refreshable
        def _results() -> None:
            if state["loading"] or not state["loaded"]:
                with ui.row().classes("w-full justify-center py-10 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading Armor…").classes("text-sm text-slate-400")
                return

            matches = filter_armor(
                state["rows"],
                search=state["search"],
                source_system=state["sub_system"],
                source_book=state["book"],
                armor_type=state["armor_type"],
                shield_only=state["shield_only"],
            )
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            ui.label(f"Showing {len(shown)} of {len(matches):,} matching armor entries").classes("text-xs text-slate-400")
            if not shown:
                ui.label("No armor matches your filters.").classes("text-sm text-slate-400 italic py-4")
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

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if r.armor_class:
                                    lbl = f"Thresh {r.armor_class}" if "/" in str(r.armor_class) else f"AC {r.armor_class}"
                                    ui.badge(lbl, color="cyan-9")
                                if r.type:
                                    ui.badge(r.type, color="indigo-8")
                                if r.is_shield:
                                    ui.badge("Shield", color="teal-9").props("outline")
                                if r.value and r.value not in {"-", "—"}:
                                    ui.label(r.value).classes("text-xs text-amber-300/90")
                                if r.owner_id:
                                    ui.badge("Custom", color="deep-purple-8").props("outline")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(lambda row=r: _copy_text(row), tooltip="Copy armor stats")

                        if is_open:
                            ui.separator().classes("my-2")
                            meta = []
                            if r.weight and r.weight not in {"-", "—"}:
                                meta.append(f"**Weight:** {r.weight}")
                            if r.value and r.value not in {"-", "—"}:
                                meta.append(f"**Cost:** {r.value}")
                            if meta:
                                render_markdown(" · ".join(meta), classes="w-full text-xs text-slate-400 px-1 mb-1")
                            detail = format_armor_detail_md(r)
                            if detail:
                                render_markdown(detail, classes="w-full text-sm text-slate-200 px-1")
                            else:
                                ui.label("(no additional armor notes)").classes("text-xs text-slate-500 italic px-1")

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


# ---------------------------------------------------------------------------
# Items / Magic Items / Cybernetics Bucket Panel
# ---------------------------------------------------------------------------


def build_items_bucket_panel(
    user: UserContext,
    system_key: str,
    bucket: ItemBucket,
    *,
    noun_plural: str = "items",
) -> Callable[[], None]:
    """Reusable granular item panel powering `magic_items`, `cybernetics`, and `items` tabs."""
    state: dict = {
        "rows": [],
        "loaded": False,
        "loading": False,
        "search": "",
        "sub_system": "__all__",
        "book": "__all__",
        "item_type": "__all__",
        "rarity": "__all__",
        "attunable_only": False,
        "consumable_only": False,
        "container_only": False,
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
            all_rows = await list_items(session, styles, owner_id=user.id)
        state["rows"] = [r for r in all_rows if classify_item_bucket(r) == bucket]
        state["loaded"] = True
        state["loading"] = False
        _filters.refresh()
        _results.refresh()

    def _copy_text(r) -> str:
        bits = [r.name]
        if r.type:
            bits.append(f"Type: {r.type}")
        if r.value and r.value not in {"-", "—"}:
            bits.append(f"Cost: {r.value}")
        detail = format_item_detail_md(r)
        return "\n".join(bits + (["", detail] if detail else []))

    with ui.column().classes("w-full gap-3"):
        with ui.row().classes(
            "w-full items-center gap-2 flex-wrap p-3 rounded-lg bg-[#161623] border border-slate-800"
        ):
            ui.input(
                placeholder=f"Search {noun_plural} by name, type, or description…",
                value=state["search"],
                on_change=lambda e: (
                    state.__setitem__("search", e.value or ""),
                    state.__setitem__("limit", PAGE_SIZE),
                    _results.refresh(),
                ),
            ).props("dense outlined dark clearable debounce=300").classes("flex-1 min-w-[220px]")

            if bucket == "magic":
                ui.checkbox(
                    "Attunement",
                    value=state["attunable_only"],
                    on_change=lambda e: (
                        state.__setitem__("attunable_only", bool(e.value)),
                        state.__setitem__("limit", PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense").classes("text-xs text-slate-300")

            if bucket in {"magic", "item"}:
                ui.checkbox(
                    "Consumable",
                    value=state["consumable_only"],
                    on_change=lambda e: (
                        state.__setitem__("consumable_only", bool(e.value)),
                        state.__setitem__("limit", PAGE_SIZE),
                        _results.refresh(),
                    ),
                ).props("dense").classes("text-xs text-slate-300")

            if bucket == "item":
                ui.checkbox(
                    "Container",
                    value=state["container_only"],
                    on_change=lambda e: (
                        state.__setitem__("container_only", bool(e.value)),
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
            itypes = sorted({(r.type or "").strip() for r in rows if (r.type or "").strip()})
            type_opts = {"__all__": "All Types", **{t: t for t in itypes}}
            rarities = sorted(
                {extract_item_rarity(r) for r in rows if extract_item_rarity(r)},
                key=lambda x: (_RARITY_ORDER.get(x.lower(), 99), x.lower()),
            )
            rarity_opts = {"__all__": "All Rarities", **{rv: rv for rv in rarities}}

            if not sub_sys_opts and len(book_opts) <= 2 and len(type_opts) <= 2 and len(rarity_opts) <= 2:
                return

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

                if len(type_opts) > 2:
                    ui.select(
                        options=type_opts,
                        value=state["item_type"] if state["item_type"] in type_opts else "__all__",
                        label="Category",
                        with_input=True,
                        on_change=lambda e: (
                            state.__setitem__("item_type", e.value or "__all__"),
                            state.__setitem__("limit", PAGE_SIZE),
                            _results.refresh(),
                        ),
                    ).props("dense outlined dark options-dense").classes("min-w-[190px]")

                if bucket == "magic" and len(rarity_opts) > 2:
                    ui.select(
                        options=rarity_opts,
                        value=state["rarity"] if state["rarity"] in rarity_opts else "__all__",
                        label="Rarity",
                        on_change=lambda e: (
                            state.__setitem__("rarity", e.value or "__all__"),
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
                    ui.label(f"Loading {noun_plural}…").classes("text-sm text-slate-400")
                return

            matches = filter_items_bucket(
                state["rows"],
                bucket,
                search=state["search"],
                source_system=state["sub_system"],
                source_book=state["book"],
                item_type=state["item_type"],
                rarity=state["rarity"],
                attunable_only=state["attunable_only"],
                consumable_only=state["consumable_only"],
                container_only=state["container_only"],
            )
            shown = matches[: state["limit"]]
            show_sys = system_key == ALL_5E_KEY

            ui.label(f"Showing {len(shown)} of {len(matches):,} matching {noun_plural}").classes("text-xs text-slate-400")
            if not shown:
                ui.label(f"No {noun_plural} match your filters.").classes("text-sm text-slate-400 italic py-4")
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

                    rar = extract_item_rarity(r) if bucket == "magic" else ""

                    with ui.card().classes("w-full p-3 bg-[#171724] border border-slate-800"):
                        with ui.row().classes("w-full items-center justify-between gap-2 cursor-pointer").on("click", _toggle):
                            with ui.row().classes("items-center gap-2 flex-wrap"):
                                ui.icon("expand_more" if is_open else "chevron_right").classes("text-slate-400")
                                ui.label(r.name).classes("text-base font-bold text-white")
                                if rar:
                                    ui.badge(rar, color=_RARITY_COLORS.get(rar.lower(), "purple-8"))
                                if r.type:
                                    ui.badge(r.type, color="indigo-8")
                                if r.is_attunable:
                                    ui.badge("Attunement", color="amber-9").props("outline")
                                if r.is_consumable:
                                    ui.badge("Consumable", color="teal-9").props("outline")
                                if r.is_container:
                                    ui.badge("Container", color="cyan-9").props("outline")
                                if r.value and r.value not in {"-", "—"}:
                                    ui.label(r.value).classes("text-xs text-amber-300/90")
                                if r.owner_id:
                                    ui.badge("Custom", color="deep-purple-8").props("outline")
                                if show_sys and r.source:
                                    ui.badge(short_label_for_style(r.source), color="blue-grey-8")
                                if r.reference:
                                    ui.label(r.reference).classes("text-[11px] text-slate-500")

                            with ui.row().classes("items-center gap-1").on("click.stop", lambda: None):
                                copy_text_button(lambda row=r: _copy_text(row), tooltip="Copy item text")

                        if is_open:
                            ui.separator().classes("my-2")
                            meta = []
                            if r.weight and r.weight not in {"-", "—"}:
                                meta.append(f"**Weight:** {r.weight}")
                            if r.value and r.value not in {"-", "—"}:
                                meta.append(f"**Cost:** {r.value}")
                            if meta:
                                render_markdown(" · ".join(meta), classes="w-full text-xs text-slate-400 px-1 mb-1")
                            detail = format_item_detail_md(r)
                            if detail:
                                render_markdown(detail, classes="w-full text-sm text-slate-200 px-1")
                            else:
                                ui.label("(no description)").classes("text-xs text-slate-500 italic px-1")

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
