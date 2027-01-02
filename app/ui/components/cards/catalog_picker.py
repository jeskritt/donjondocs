"""
AI Helper Docstring
Purpose: Fast, searchable Auto-Fill Catalog Picker modal (`open_catalog_picker_dialog`) for adding official seeded cards or user/DM-shared custom cards from `global_cards` into a character's deck. Supports multi-add without closing, card-type/category/scope/search filters, live rendered card preview, and both "Add to Deck" and "Add & Pin" actions.
Interactions:
- `app.services.card_service`: `list_global_cards`, `list_global_card_categories`, `add_card_from_catalog`.
- `app.ui.components.cards.card_face.render_card_face`: live preview pane.
- Called by `deck_panel.py` and `pinned_strip.py`.
"""

from __future__ import annotations

from typing import Awaitable, Callable

from nicegui import context as nicegui_context, ui

from app.rule_systems import SystemFamily
from app.schemas.card_systems import CardSystemConfig
from app.services.card_service import (
    CardServiceError,
    add_card_from_catalog,
    list_global_card_categories,
    list_global_cards,
)
from app.services.session import service_session
from app.ui.components.cards.card_face import card_accent_color, render_card_face
from app.ui.theme import DIALOG_CARD_STYLE, notify_error, notify_success
from app.user_context import UserContext


async def open_catalog_picker_dialog(
    *,
    char_id: str,
    user: UserContext,
    config: CardSystemConfig,
    hero_vd: dict | None = None,
    default_card_type: str = "ability",
    default_category: str = "",
    hero_domains: list[str] | None = None,
    hero_level: int | None = None,
    on_added: Callable[[], Awaitable[None]],
    on_equip_kit: Callable[[object], Awaitable[None]] | None = None,
    on_track_treasure: Callable[[object], None] | None = None,
) -> None:
    """Open the searchable split-pane Auto-Fill Card Catalog Picker dialog."""
    is_daggerheart = config.family == SystemFamily.DAGGERHEART
    hero_domain_set = {d.strip().lower() for d in (hero_domains or []) if d.strip()}
    picker_state: dict = {
        "card_type": default_card_type,
        "category": default_category,
        "scope": "all",
        "search": "",
        "my_domains_only": bool(is_daggerheart and default_card_type == "domain" and hero_domain_set),
        "results": [],
        "selected": None,
        "added_ids": set(),
    }

    async def _fetch_categories(ctype: str) -> list[str]:
        async with service_session() as session:
            return await list_global_card_categories(
                session,
                user,
                source=config.style.value,
                card_type=ctype if ctype != "all" else None,
            )

    async def _fetch_results() -> None:
        ctype = picker_state["card_type"]
        cat = picker_state["category"]
        async with service_session() as session:
            rows = await list_global_cards(
                session,
                user,
                source=config.style.value,
                card_type=None if ctype == "all" else ctype,
                category=cat or None,
                scope=picker_state["scope"],
                search=picker_state["search"] or None,
                limit=250,
            )
        rows_list = list(rows)
        if (
            is_daggerheart
            and picker_state["my_domains_only"]
            and ctype == "domain"
            and hero_domain_set
        ):
            rows_list = [
                r
                for r in rows_list
                if (r.category or "").strip().lower() in hero_domain_set
                and (hero_level is None or r.level is None or r.level <= hero_level)
            ]
        picker_state["results"] = rows_list
        if picker_state["results"]:
            cur_sel = picker_state["selected"]
            if cur_sel is None or not any(r.id == cur_sel.id for r in picker_state["results"]):
                picker_state["selected"] = picker_state["results"][0]
        else:
            picker_state["selected"] = None

    init_cats = await _fetch_categories(default_card_type)
    if default_category and default_category not in init_cats:
        picker_state["category"] = ""
    await _fetch_results()

    picker_client = nicegui_context.client
    with picker_client.content, ui.dialog() as dlg, ui.card().classes(
        "w-full max-w-5xl max-h-[88vh] flex flex-col flex-nowrap p-5 gap-3"
    ).style(DIALOG_CARD_STYLE):
        with ui.row().classes("w-full items-center justify-between shrink-0"):
            with ui.column().classes("gap-0"):
                ui.label(f"Add {config.style.value} Cards from Catalog").classes("text-lg font-bold text-white")
                ui.label("Official rulebook cards + your custom & DM-shared cards. Click Add as many times as needed.").classes(
                    "text-xs text-slate-400"
                )
            ui.button(icon="close", on_click=dlg.close, color=None).props("flat round dense").classes("text-slate-400")

        # Filter bar
        type_opts = {"all": "All Types", **{t.key: t.label for t in config.card_types}}
        with ui.row().classes("w-full gap-2 items-center flex-wrap shrink-0"):
            type_sel = ui.select(
                options=type_opts,
                value=picker_state["card_type"],
                label="Type",
            ).props("dense outlined dark").classes("w-40")

            cat_sel = ui.select(
                options={"": "All Categories", **{c: c for c in init_cats}},
                value=picker_state["category"],
                label="Category / Class",
                with_input=True,
            ).props("dense outlined dark").classes("w-52")

            scope_sel = ui.select(
                options={"all": "All Sources", "official": "Official", "mine": "My Custom", "community": "Shared DM"},
                value="all",
                label="Source",
            ).props("dense outlined dark").classes("w-36")

            search_in = ui.input(
                placeholder="Search title, cost, keyword, or effect…",
                value="",
            ).props("dense outlined dark clearable").classes("flex-1 min-w-[200px]")

            my_dom_sw = None
            if is_daggerheart and hero_domain_set:
                dom_lbl = f"My Domains ({', '.join(hero_domains or [])}) ≤ L{hero_level or 10}"
                my_dom_sw = ui.switch(dom_lbl, value=picker_state["my_domains_only"]).props("dense").classes(
                    "text-xs text-purple-200"
                )

        @ui.refreshable
        def _results_list():
            rows = picker_state["results"]
            if not rows:
                ui.label("No matching cards found.").classes("text-xs text-slate-400 p-4 text-center w-full")
                return
            sel = picker_state["selected"]
            for card in rows:
                is_sel = sel is not None and sel.id == card.id
                is_added = card.id in picker_state["added_ids"]
                accent = card_accent_color(card, config)
                row_cls = (
                    "w-full p-2 rounded-lg cursor-pointer border transition-colors "
                    + (
                        "bg-slate-800/95 border-rose-500/70"
                        if is_sel
                        else "bg-slate-900/50 border-slate-800 hover:bg-slate-800/60"
                    )
                )

                def _select(c=card):
                    picker_state["selected"] = c
                    _results_list.refresh()
                    _preview_pane.refresh()

                with ui.row().classes(f"{row_cls} items-center justify-between gap-2 flex-nowrap").style(
                    f"border-left: 3px solid {accent};"
                ).on("click", _select):
                    with ui.column().classes("gap-0 min-w-0 flex-1"):
                        with ui.row().classes("items-center gap-1.5 flex-nowrap"):
                            ui.label(card.title).classes("text-xs font-bold text-slate-100 truncate")
                            if card.owner_id is not None:
                                ui.badge("DM" if card.is_public else "Custom", color="purple-8").classes("text-[9px]")
                            if is_added:
                                ui.badge("Added", color="teal-9").classes("text-[9px]")
                        bits = [card.category or card.card_type]
                        if card.level is not None:
                            bits.append(f"L{card.level}")
                        if card.subtype:
                            bits.append(card.subtype)
                        ui.label(" • ".join(bits)).classes("text-[10px] text-slate-400 truncate")

                    if card.cost:
                        ui.label(card.cost).classes(
                            "text-[10px] font-semibold px-1.5 py-0.5 rounded bg-slate-800 text-slate-200 shrink-0"
                        )

        async def _do_add(zone: str) -> None:
            card = picker_state["selected"]
            if card is None:
                return
            try:
                async with service_session() as session:
                    await add_card_from_catalog(session, char_id, card.id, user, zone=zone)
            except CardServiceError as exc:
                notify_error(exc.message)
                return
            picker_state["added_ids"].add(card.id)
            notify_success(f"Added '{card.title}'" + (" (pinned)" if zone == config.pinned_zone_key else ""))
            _results_list.refresh()
            _preview_pane.refresh()
            await on_added()

        @ui.refreshable
        def _preview_pane():
            card = picker_state["selected"]
            if card is None:
                ui.label("Select a card on the left to preview.").classes("text-sm text-slate-400 p-6 text-center w-full")
                return
            accent = card_accent_color(card, config)
            with ui.column().classes("w-full gap-3"):
                with ui.card().classes("w-full p-4 gap-2 bg-[#171724] border border-slate-700/80").style(
                    f"border-top: 3px solid {accent};"
                ):
                    render_card_face(card, config=config, hero_vd=hero_vd, compact=False)
                    if card.reference:
                        ui.label(f"Source: {card.reference}").classes("text-[10px] text-slate-500 mt-1")

                with ui.row().classes("w-full justify-end gap-2"):
                    if is_daggerheart:
                        if card.card_type == "domain":
                            ui.button(
                                "Add to Vault",
                                icon="inventory_2",
                                on_click=lambda: _do_add("vault"),
                                color=None,
                            ).props("outline no-caps").classes("text-slate-200 border-slate-600")
                            ui.button(
                                "Add to Loadout",
                                icon="bolt",
                                on_click=lambda: _do_add("loadout"),
                                color=None,
                            ).props("unelevated no-caps").classes("bg-purple-600 hover:bg-purple-500 text-white px-4")
                        else:
                            ui.button(
                                "Add to Heritage & Features",
                                icon="add",
                                on_click=lambda: _do_add("active"),
                                color=None,
                            ).props("unelevated no-caps").classes("bg-purple-600 hover:bg-purple-500 text-white px-4")
                    else:
                        if (
                            config.family == SystemFamily.DRAW_STEEL
                            and card.card_type == "kit"
                            and callable(on_equip_kit)
                        ):
                            async def _do_equip_kit(c=card) -> None:
                                await on_equip_kit(c)
                                picker_state["added_ids"].add(c.id)
                                _results_list.refresh()
                                _preview_pane.refresh()

                            ui.button(
                                "Equip as Active Kit",
                                icon="shield",
                                on_click=_do_equip_kit,
                                color=None,
                            ).props("unelevated no-caps").classes("bg-amber-700 hover:bg-amber-600 text-white px-4")
                        if (
                            config.family == SystemFamily.DRAW_STEEL
                            and card.card_type == "treasure"
                            and str(card.subtype or "").lower() != "consumable"
                            and callable(on_track_treasure)
                        ):
                            async def _do_add_and_track(c=card) -> None:
                                try:
                                    async with service_session() as session:
                                        await add_card_from_catalog(session, char_id, c.id, user, zone="deck")
                                except CardServiceError as exc:
                                    notify_error(exc.message)
                                    return
                                notify_success(f"Added '{c.title}'")
                                dlg.close()
                                await on_added()
                                with picker_client.content:
                                    on_track_treasure(c)

                            ui.button(
                                "Add & Track Bonuses",
                                icon="auto_fix_high",
                                on_click=_do_add_and_track,
                                color=None,
                            ).props("unelevated no-caps").classes("bg-indigo-700 hover:bg-indigo-600 text-white px-4")
                        ui.button(
                            "Add to Deck",
                            icon="add",
                            on_click=lambda: _do_add("deck"),
                            color=None,
                        ).props("outline no-caps").classes("text-slate-200 border-slate-600")
                        ui.button(
                            "Add & Pin",
                            icon="push_pin",
                            on_click=lambda: _do_add(config.pinned_zone_key),
                            color=None,
                        ).props("unelevated no-caps").classes("bg-rose-600 hover:bg-rose-500 text-white px-4")

        # Split-pane body
        with ui.row().classes("w-full flex-1 min-h-0 gap-3 flex-nowrap overflow-hidden"):
            with ui.scroll_area().classes("w-2/5 h-[52vh] pr-2 border-r border-slate-800"):
                with ui.column().classes("w-full gap-1.5"):
                    _results_list()
            with ui.scroll_area().classes("w-3/5 h-[52vh] pr-2"):
                _preview_pane()

        async def _on_type_change(e) -> None:
            picker_state["card_type"] = str(e.value or "all")
            picker_state["category"] = ""
            cats = await _fetch_categories(picker_state["card_type"])
            cat_sel.set_options({"": "All Categories", **{c: c for c in cats}}, value="")
            await _fetch_results()
            _results_list.refresh()
            _preview_pane.refresh()

        async def _on_filter_change() -> None:
            picker_state["category"] = str(cat_sel.value or "")
            picker_state["scope"] = str(scope_sel.value or "all")
            picker_state["search"] = str(search_in.value or "").strip()
            if my_dom_sw is not None:
                picker_state["my_domains_only"] = bool(my_dom_sw.value)
            await _fetch_results()
            _results_list.refresh()
            _preview_pane.refresh()

        type_sel.on_value_change(_on_type_change)
        cat_sel.on_value_change(lambda _: _on_filter_change())
        scope_sel.on_value_change(lambda _: _on_filter_change())
        search_in.on_value_change(lambda _: _on_filter_change())
        if my_dom_sw is not None:
            my_dom_sw.on_value_change(lambda _: _on_filter_change())

        with ui.row().classes("w-full justify-between items-center pt-1 border-t border-slate-800 shrink-0"):
            ui.label(f"Showing up to 250 cards per filter").classes("text-[11px] text-slate-500")
            ui.button("Done", on_click=dlg.close, color=None).props("flat no-caps").classes("text-slate-300")

    dlg.open()
