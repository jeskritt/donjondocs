"""
AI Helper Docstring
Purpose: Default Landing view (`/`) following a successful auth attempt. Shows workspace counts, recent characters, and quick-launch cards for every DonjonDocs tool.
Interactions:
- `app.ui.components.*`: Leverages standard wrappers. Reads identity via `current_user_context()` (middleware-populated).
- Loads workspace counts & recent characters asynchronously via `defer_load` so remote DB latency never blocks initial render.
"""

from __future__ import annotations

from nicegui import ui

from app.rule_systems import SheetStyle, short_label_for_style, system_spec_for
from app.services.character_service import list_user_characters
from app.services.combat_service import list_encounters
from app.services.creature_service import list_creatures_visible_to
from app.services.domain_service import list_domains_visible_to
from app.services.session import service_session
from app.ui.async_helpers import defer_load
from app.ui.auth import current_user_context
from app.ui.components.header import build_header
from app.ui.components.sidebar import build_sidebar
from app.ui.theme import SHEET_CARD_CLASSES, apply_global_styles, role_badge_html
from app.user_roles import UserRole


@ui.page("/")
async def dashboard_page():
    """Main dashboard page — authenticated users only."""
    me = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Dashboard — DonjonDocs")

    build_header()
    build_sidebar()

    summary: dict = {
        "loaded": False,
        "characters": 0,
        "creatures": 0,
        "encounters": 0,
        "domains": 0,
        "recent_chars": [],
    }

    async def _load_summary() -> None:
        try:
            async with service_session() as session:
                chars = await list_user_characters(session, me.id)
                creatures = await list_creatures_visible_to(session, me)
                encounters = await list_encounters(session, me)
                domains = await list_domains_visible_to(session, me)
            owned_creatures = [c for c in creatures if c.owner_id == me.id]
            summary["characters"] = len(chars)
            summary["creatures"] = len(owned_creatures)
            summary["encounters"] = len(encounters)
            summary["domains"] = len(domains)
            summary["recent_chars"] = [
                {
                    "id": c.id,
                    "name": c.name,
                    "style": c.style,
                    "updated": c.updated_at.strftime("%b %d, %Y") if c.updated_at else "",
                }
                for c in chars[:4]
            ]
        except Exception:
            pass
        summary["loaded"] = True
        _overview_section.refresh()
        _recent_section.refresh()

    with ui.column().classes("page-content gap-6"):
        # Hero welcome banner
        with ui.row().classes(
            "w-full items-center justify-between flex-wrap gap-4 p-5 rounded-xl "
            "bg-[#1a1a28] border border-slate-700/70"
        ):
            with ui.column().classes("gap-1"):
                with ui.row().classes("items-center gap-3 flex-wrap"):
                    ui.label(f"Welcome back, {me.username}").classes("text-2xl sm:text-3xl font-bold text-white tracking-tight")
                    ui.html(role_badge_html(me.role.value))
                ui.label("Your tabletop workspace — character sheets, monsters, combat encounters, and domains.").classes(
                    "text-sm text-slate-400"
                )

            with ui.row().classes("items-center gap-2 flex-wrap"):
                ui.button(
                    "New Character",
                    icon="post_add",
                    on_click=lambda: ui.navigate.to("/sheet/new"),
                    color="primary",
                ).props("unelevated no-caps").classes("rounded-lg px-4")
                ui.button(
                    "Monster Forge",
                    icon="auto_fix_high",
                    on_click=lambda: ui.navigate.to("/creatures/forge"),
                    color=None,
                ).props("outline no-caps").classes("text-amber-300 border-amber-500/50 hover:bg-amber-500/10 rounded-lg px-3.5")

        # Workspace counts strip
        @ui.refreshable
        def _overview_section():
            tiles = [
                ("Characters", summary["characters"], "groups", "/characters", "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"),
                ("My Creatures", summary["creatures"], "pets", "/creatures", "bg-amber-500/15 text-amber-300 border-amber-500/30"),
                ("Encounters", summary["encounters"], "sports_martial_arts", "/combat", "bg-rose-500/15 text-rose-300 border-rose-500/30"),
                ("Domains", summary["domains"], "fort", "/domains", "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"),
            ]
            with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4"):
                for title, count, icon_name, path, tint_cls in tiles:
                    with ui.card().classes("stat-card cursor-pointer w-full").on(
                        "click", lambda p=path: ui.navigate.to(p)
                    ):
                        with ui.row().classes("w-full items-center justify-between no-wrap"):
                            with ui.column().classes("gap-0.5"):
                                ui.label(title).classes("text-[11px] font-semibold uppercase tracking-wider text-slate-400")
                                val_txt = str(count) if summary["loaded"] else "…"
                                ui.label(val_txt).classes("text-3xl font-bold text-white leading-tight")
                            with ui.element("div").classes(
                                f"w-11 h-11 rounded-xl border flex items-center justify-center shrink-0 {tint_cls}"
                            ):
                                ui.icon(icon_name, size="sm")

        _overview_section()

        # Recent characters strip
        @ui.refreshable
        def _recent_section():
            recent = summary["recent_chars"]
            if not summary["loaded"] or not recent:
                return
            with ui.column().classes("w-full gap-3"):
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon("history", size="sm").classes("text-indigo-400")
                        ui.label("Jump Back In").classes("text-base font-bold text-white")
                    ui.button(
                        "View All Characters",
                        icon="arrow_forward",
                        on_click=lambda: ui.navigate.to("/characters"),
                        color=None,
                    ).props("flat dense no-caps size=sm").classes("text-indigo-300")

                with ui.element("div").classes("w-full grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3"):
                    for ch in recent:
                        try:
                            spec = system_spec_for(ch["style"])
                            accent = spec.card_color
                            sys_lbl = short_label_for_style(ch["style"])
                        except Exception:
                            accent = "#6366F1"
                            sys_lbl = str(ch["style"])
                        with ui.card().classes(
                            "w-full p-3.5 gap-2 bg-[#1a1a28] border border-slate-700/70 rounded-xl "
                            "cursor-pointer hover:border-indigo-500/60 transition-colors"
                        ).style(f"border-left: 3px solid {accent};").on(
                            "click", lambda cid=ch["id"]: ui.navigate.to(f"/character/{cid}")
                        ):
                            ui.label(ch["name"]).classes("text-sm font-bold text-white truncate w-full")
                            with ui.row().classes("w-full items-center justify-between gap-2"):
                                ui.label(sys_lbl).classes(
                                    "text-[10px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded bg-slate-800/90 text-slate-200"
                                )
                                if ch["updated"]:
                                    ui.label(ch["updated"]).classes("text-[11px] text-slate-500")

        _recent_section()

        # Quick-launch workspace cards
        with ui.column().classes("w-full gap-3"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("apps", size="sm").classes("text-purple-400")
                ui.label("Workspace Tools").classes("text-base font-bold text-white")

            tools = [
                (
                    "My Characters",
                    "View, export, import, and play your active sheets across all 11 systems.",
                    "library_books",
                    "/characters",
                    "text-indigo-400",
                    "Open Characters",
                ),
                (
                    "Creature Catalog",
                    "Browse seeded bestiaries, templates, and your personal monster stat blocks.",
                    "pets",
                    "/creatures",
                    "text-amber-400",
                    "Open Catalog",
                ),
                (
                    "5e Monster Forge",
                    "Craft CR-balanced 5e monsters using Forge of Foes dials and bestiary powers.",
                    "auto_fix_high",
                    "/creatures/forge",
                    "text-orange-400",
                    "Open Forge",
                ),
                (
                    "Combat Tracker",
                    "Run encounters with initiative, spotlight turns, conditions, and difficulty math.",
                    "sports_martial_arts",
                    "/combat",
                    "text-rose-400",
                    "Open Tracker",
                ),
                (
                    "System Library",
                    "Search spells, weapons, armor, maneuvers, shadow amps, and ability cards.",
                    "auto_stories",
                    "/library",
                    "text-cyan-400",
                    "Browse Library",
                ),
                (
                    "Domains Tracker",
                    "Manage collaborative bastions, strongholds, towns, and custom domains.",
                    "fort",
                    "/domains",
                    "text-emerald-400",
                    "Open Domains",
                ),
            ]

            with ui.element("div").classes("w-full grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4"):
                for title, desc, icon_name, path, icon_cls, cta in tools:
                    with ui.card().classes(
                        f"{SHEET_CARD_CLASSES} justify-between cursor-pointer hover:border-indigo-500/60 transition-colors"
                    ).on("click", lambda p=path: ui.navigate.to(p)):
                        with ui.column().classes("gap-2"):
                            with ui.row().classes("items-center gap-2.5"):
                                ui.icon(icon_name, size="sm").classes(icon_cls)
                                ui.label(title).classes("text-base font-bold text-white")
                            ui.label(desc).classes("text-xs text-slate-400 leading-relaxed")
                        with ui.row().classes("w-full justify-end pt-1"):
                            ui.label(f"{cta} →").classes("text-xs font-semibold text-indigo-300")

        # Account & Admin strip
        with ui.row().classes("w-full gap-4 flex-wrap"):
            with ui.card().classes(f"{SHEET_CARD_CLASSES} flex-1 min-w-[260px]"):
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.row().classes("items-center gap-2.5"):
                        ui.icon("verified_user", size="sm").classes("text-emerald-400")
                        with ui.column().classes("gap-0"):
                            ui.label("Account & Profile").classes("text-sm font-bold text-white")
                            ui.label(f"{me.role.value.title()} • Active").classes("text-xs text-slate-400")
                    ui.button(
                        "Edit Profile",
                        icon="edit",
                        on_click=lambda: ui.navigate.to("/profile"),
                        color=None,
                    ).props("outline dense no-caps size=sm").classes("text-indigo-300 border-indigo-500/50 px-3 rounded-lg")

            if me.role == UserRole.ADMIN:
                with ui.card().classes(f"{SHEET_CARD_CLASSES} flex-1 min-w-[260px]"):
                    with ui.row().classes("w-full items-center justify-between"):
                        with ui.row().classes("items-center gap-2.5"):
                            ui.icon("admin_panel_settings", size="sm").classes("text-rose-400")
                            with ui.column().classes("gap-0"):
                                ui.label("Administration").classes("text-sm font-bold text-white")
                                ui.label("Users, rule data reseeding & backups").classes("text-xs text-slate-400")
                        ui.button(
                            "Open Admin Panel",
                            icon="admin_panel_settings",
                            on_click=lambda: ui.navigate.to("/admin/users"),
                            color=None,
                        ).props("outline dense no-caps size=sm").classes("text-rose-300 border-rose-500/50 px-3 rounded-lg")

    defer_load(_load_summary)
