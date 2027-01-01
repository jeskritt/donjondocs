"""
AI Helper Docstring
Purpose: Unified System Library page at `/library` and `/library/{system_slug}`. Replaces the standalone `/cards` Card Library with a comprehensive, system-aware rulebook compendium browser covering all 11 supported RPG systems plus `All 5e Systems (Combined)` cross-system mode. Dynamically renders only populated granular tabs per system (Cards, Spells/Vigor/Psionics/Hacks/Exploits, Combat Maneuvers, Weapons, Armor, Magic Items, Cybernetics/Augmentations, Shadow Amps, Items & Gear, Vehicles/Starships/Drones/Mounts, and Classes/Destinies/Skills) with live counts, debounced search, rich filters, pagination, and full custom Card CRUD/Import/Export for card-based systems.
Interactions:
- `app.services.library_browser_service`: `LIBRARY_SYSTEM_OPTIONS`, `get_system_library_tabs`, `resolve_system_key`.
- `app.ui.components.library.*`: modular per-category browser panels.
- `app.schemas.card_systems`: per-system license footers (Draw Steel Creator License, Daggerheart DPCGL).
- `app.services.user_service.update_user_preferences`: remembers last selected system in `User.preferences["library_system"]`.
"""

from __future__ import annotations

from nicegui import ui

from app.rule_systems import SYSTEM_SPECS, SheetStyle
from app.schemas.card_systems import card_system_for_source
from app.services.library_browser_service import (
    ALL_5E_KEY,
    LIBRARY_SYSTEM_OPTIONS,
    LibraryTabSpec,
    get_system_library_tabs,
    resolve_system_key,
)
from app.services.session import service_session
from app.services.user_service import update_user_preferences
from app.ui.async_helpers import defer_load
from app.ui.auth import current_user_context, current_user_preferences
from app.ui.components.header import build_header
from app.ui.components.library.cards_panel import build_cards_panel
from app.ui.components.library.gear_panels import (
    build_armor_panel,
    build_items_bucket_panel,
    build_weapons_panel,
)
from app.ui.components.library.maneuvers_panel import build_maneuvers_panel
from app.ui.components.library.options_panel import build_options_panel
from app.ui.components.library.reference_panels import (
    build_reference_panel,
    build_shadow_amps_panel,
)
from app.ui.components.library.spells_panel import build_spells_panel
from app.ui.components.library.vehicles_panel import build_vehicles_panel
from app.ui.components.sidebar import build_sidebar
from app.ui.theme import apply_global_styles


def _render_system_library(initial_system: str | None = None, initial_tab: str = "") -> None:
    """Shared page body for `/library` and `/library/{system_slug}`."""
    user = current_user_context()
    prefs = current_user_preferences()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("System Library — DonjonDocs")

    build_header()
    build_sidebar()

    saved_sys = str(prefs.get("library_system") or "")
    default_sys = resolve_system_key(
        initial_system if initial_system else (saved_sys or ALL_5E_KEY),
        default=ALL_5E_KEY,
    )

    state: dict = {
        "system_key": default_sys,
        "tabs": [],           # list[LibraryTabSpec]
        "active_tab": (initial_tab or "").strip().lower(),
        "loading_tabs": True,
        "loaders": {},        # tab_key -> async ensure_loaded()
    }

    async def _load_system_tabs(system_key: str, *, requested_tab: str = "") -> None:
        state["system_key"] = system_key
        state["loading_tabs"] = True
        state["loaders"] = {}
        _tabs_area.refresh()

        async with service_session() as session:
            tabs = await get_system_library_tabs(session, system_key, user)

        state["tabs"] = tabs
        valid_keys = [t.key for t in tabs]
        if requested_tab and requested_tab in valid_keys:
            state["active_tab"] = requested_tab
        elif state["active_tab"] in valid_keys:
            pass
        else:
            state["active_tab"] = valid_keys[0] if valid_keys else ""
        state["loading_tabs"] = False
        await _tabs_area.refresh()

        # Trigger initial lazy load for the active tab
        loader = state["loaders"].get(state["active_tab"])
        if callable(loader):
            await loader()

    async def _on_system_change(e) -> None:
        new_key = str(e.value or ALL_5E_KEY)
        if new_key == state["system_key"] and not state["loading_tabs"]:
            return
        prefs["library_system"] = new_key
        try:
            async with service_session() as session:
                await update_user_preferences(session, user.id, {"library_system": new_key})
        except Exception:
            pass
        await _load_system_tabs(new_key)

    def _mount_panel(tab: LibraryTabSpec, sys_key: str):
        k = tab.key
        if k == "cards":
            return build_cards_panel(user, sys_key)
        if k == "spells":
            return build_spells_panel(user, sys_key)
        if k == "maneuvers":
            return build_maneuvers_panel(user, sys_key)
        if k == "weapons":
            return build_weapons_panel(user, sys_key)
        if k == "armor":
            return build_armor_panel(user, sys_key)
        if k == "magic_items":
            return build_items_bucket_panel(user, sys_key, "magic", noun_plural="magic items")
        if k == "cybernetics":
            return build_items_bucket_panel(user, sys_key, "cybernetic", noun_plural=tab.label.lower())
        if k == "items":
            return build_items_bucket_panel(user, sys_key, "item", noun_plural="items")
        if k == "vehicles":
            return build_vehicles_panel(user, sys_key)
        if k == "shadow_amps":
            return build_shadow_amps_panel(user, sys_key)
        if k == "options":
            return build_options_panel(user, sys_key)
        if k == "reference":
            return build_reference_panel(user, sys_key)
        return None

    with ui.column().classes("page-content"):
        # Top header bar + Game System switcher
        with ui.row().classes("w-full items-center justify-between gap-3 flex-wrap mb-3"):
            with ui.column().classes("gap-0"):
                ui.label("System Library").classes("text-2xl font-bold text-white")
                ui.label(
                    "Browse rulebook character options, class features, archetypes, heritages, cultures, backgrounds, feats, spells, maneuvers, gear, vehicles, cards, and classes across every system."
                ).classes("text-xs text-slate-400")

            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.select(
                    options=LIBRARY_SYSTEM_OPTIONS,
                    value=state["system_key"],
                    label="Game System",
                    on_change=_on_system_change,
                ).props("dense outlined dark options-dense").classes("min-w-[260px]")

                ui.button(
                    "Bestiary",
                    icon="pets",
                    on_click=lambda: ui.navigate.to("/creatures?tab=bestiary"),
                    color=None,
                ).props("outline no-caps dense").classes("text-amber-300 border-amber-500/40 px-3").tooltip(
                    "Open System Bestiary & Templates in Creature Catalog"
                )

        @ui.refreshable
        def _tabs_area() -> None:
            if state["loading_tabs"]:
                with ui.row().classes("w-full justify-center py-12 items-center gap-2"):
                    ui.spinner("dots", size="md", color="indigo")
                    ui.label("Loading System Library…").classes("text-sm text-slate-400")
                return

            tabs: list[LibraryTabSpec] = state["tabs"]
            sys_key = state["system_key"]
            if not tabs:
                with ui.card().classes("w-full p-8 items-center text-center bg-[#161623] border border-slate-800"):
                    ui.label("No catalog entries found for this system yet.").classes("text-sm text-slate-400")
                return

            # Accent chip / system description blurb
            try:
                spec = SYSTEM_SPECS.get(SheetStyle(sys_key))
            except ValueError:
                spec = None
            if spec is not None:
                with ui.row().classes("w-full items-center gap-2 mb-1"):
                    ui.icon(spec.card_icon, size="xs").style(f"color: {spec.card_color};")
                    ui.label(spec.card_description).classes("text-xs text-slate-400")

            async def _on_tab_change(e) -> None:
                new_tab = str(e.value or "")
                state["active_tab"] = new_tab
                loader = state["loaders"].get(new_tab)
                if callable(loader):
                    await loader()

            with ui.tabs(value=state["active_tab"], on_change=_on_tab_change).classes(
                "w-full border-b border-slate-800 mb-3"
            ).props("align=left dense no-caps inline-label outside-arrows mobile-arrows") as lib_tabs:
                for t in tabs:
                    ui.tab(t.key, label=f"{t.label} ({t.count:,})", icon=t.icon)
            lib_tabs.bind_value(state, "active_tab")

            state["loaders"] = {}
            with ui.tab_panels(lib_tabs, value=state["active_tab"]).bind_value(state, "active_tab").classes(
                "w-full bg-transparent p-0"
            ):
                for t in tabs:
                    with ui.tab_panel(t.key).classes("p-0"):
                        loader = _mount_panel(t, sys_key)
                        if callable(loader):
                            state["loaders"][t.key] = loader

            # Per-system license footer (e.g. Draw Steel Creator License, Daggerheart DPCGL)
            card_cfg = card_system_for_source(sys_key)
            if card_cfg is not None and card_cfg.license_footer:
                ui.label(card_cfg.license_footer).classes(
                    "w-full text-center text-[11px] text-slate-500 pt-4"
                )

        _tabs_area()

    async def _initial_load() -> None:
        await _load_system_tabs(state["system_key"], requested_tab=state["active_tab"])

    defer_load(_initial_load)


@ui.page("/library")
async def system_library_page(system: str = "", tab: str = ""):
    """Unified System Library page (all 11 systems + All 5e combined)."""
    _render_system_library(initial_system=system or None, initial_tab=tab)


@ui.page("/library/{system_slug}")
async def system_library_by_slug_page(system_slug: str, tab: str = ""):
    """Direct per-system System Library view (e.g. `/library/a5e`, `/library/draw_steel`, `/library/daggerheart`)."""
    _render_system_library(initial_system=system_slug, initial_tab=tab)
