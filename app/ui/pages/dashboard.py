"""
AI Helper Docstring
Purpose: Default Landing view (`/`) following a successful auth attempt. Shows metrics, role overviews, and system checks.
Interactions:
- `app.ui.components.*`: Leverages standard wrappers. Reads identity via `current_user_context()` (middleware-populated).
"""

"""Dashboard page — /

Landing page after login. Shows user greeting, role badge, and quick stats.
"""

from nicegui import ui

from app.user_roles import UserRole
from app.ui.auth import current_user_context
from app.ui.theme import apply_global_styles, role_badge_html
from app.ui.components.header import build_header
from app.ui.components.sidebar import build_sidebar


@ui.page("/")
async def dashboard_page():
    """Main dashboard page — authenticated users only."""
    me = current_user_context()

    ui.dark_mode(True)
    apply_global_styles()
    ui.page_title("Dashboard — DonjonDocs")

    build_header()
    build_sidebar()

    # Content area
    with ui.column().classes("page-content"):
        # Welcome section
        with ui.row().classes("items-center gap-3 mb-6"):
            ui.label(f"Welcome back, {me.username}").classes("text-3xl font-bold text-slate-200")
            ui.html(role_badge_html(me.role.value))

        ui.label("Your workspace at a glance").classes("text-sm mb-6 text-slate-400")

        # Stats cards
        with ui.row().classes("w-full gap-4 flex-wrap"):
            # Role card
            with ui.card().classes("stat-card flex-1 min-w-[250px]"):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("verified_user", size="md").classes("text-indigo-600")
                    with ui.column().classes("gap-0"):
                        ui.label("Account Role").classes("text-xs font-semibold uppercase tracking-wider text-slate-400")
                        ui.label(me.role.value.title()).classes("text-xl font-bold text-slate-200")

            # Status card
            with ui.card().classes("stat-card flex-1 min-w-[250px]"):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("check_circle", size="md").classes("text-emerald-500")
                    with ui.column().classes("gap-0"):
                        ui.label("Account Status").classes("text-xs font-semibold uppercase tracking-wider text-slate-400")
                        ui.label("Active").classes("text-xl font-bold text-slate-200")

            # Quick action card
            with ui.card().classes("stat-card flex-1 min-w-[250px]"):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("settings", size="md").classes("text-amber-500")
                    with ui.column().classes("gap-0"):
                        ui.label("Quick Actions").classes("text-xs font-semibold uppercase tracking-wider text-slate-400")
                        ui.button(
                            "Edit Profile",
                            on_click=lambda: ui.navigate.to("/profile"),
                            icon="edit",
                            color=None,
                        ).props("flat no-caps dense").classes("text-indigo-400")

        # Characters section
        ui.separator().classes("my-6")
        with ui.row().classes("items-center gap-2 mb-4"):
            ui.icon("group", size="sm").classes("text-purple-500")
            ui.label("Characters").classes("text-lg font-semibold text-slate-200")

        with ui.row().classes("w-full gap-4 flex-wrap"):
            with ui.card().classes("stat-card flex-1 min-w-[250px]"):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("library_books", size="md").classes("text-purple-500")
                    with ui.column().classes("gap-0"):
                        ui.label("My Characters").classes("text-xs font-semibold uppercase tracking-wider text-slate-400")
                        ui.button("View All", on_click=lambda: ui.navigate.to("/characters"), color=None).props("flat no-caps dense").classes("text-slate-200")

            with ui.card().classes("stat-card flex-1 min-w-[250px]"):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("add_circle", size="md").classes("text-emerald-500")
                    with ui.column().classes("gap-0"):
                        ui.label("Create").classes("text-xs font-semibold uppercase tracking-wider text-slate-400")
                        ui.button("New Sheet", on_click=lambda: ui.navigate.to("/sheet/new"), color=None).props("flat no-caps dense").classes("text-slate-200")

        # Admin section
        if me.role == UserRole.ADMIN:
            ui.separator().classes("my-6")
            with ui.row().classes("items-center gap-2 mb-4"):
                ui.icon("admin_panel_settings", size="sm").classes("text-red-500")
                ui.label("Admin Panel").classes("text-lg font-semibold text-slate-200")

            with ui.card().classes("stat-card"):
                ui.button(
                    "Open Admin Panel",
                    on_click=lambda: ui.navigate.to("/admin/users"),
                    icon="admin_panel_settings",
                    color=None,
                ).props("flat no-caps").classes("text-indigo-400")
