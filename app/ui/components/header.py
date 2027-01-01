"""
AI Helper Docstring
Purpose: The universal top level UI bar rendering app titles and User drop-down menus (Logout, Settings).
Interactions:
- `app.ui.pages.*`: Hooked immediately onto Dashboard, Admin panels, etc for navigation.
"""

"""Top navigation header component."""

from nicegui import app, ui

from app.config import get_settings
from app.user_roles import UserRole
from app.ui.auth import current_user_context
from app.ui.components.brand_icon import render_brand_icon
from app.ui.components.dice_roller import build_dice_roller_trigger


def build_header():
    """Build the top navigation bar."""
    settings = get_settings()
    me = current_user_context()

    with ui.header().classes("items-center justify-between px-6 py-2").style(
        "background: rgba(19, 19, 29, 0.95); backdrop-filter: blur(10px); "
        "border-bottom: 1px solid rgba(79, 70, 229, 0.2);"
    ):
        # Left: App name
        with ui.row().classes("items-center gap-2.5 cursor-pointer no-wrap").on(
            "click", lambda: ui.navigate.to("/")
        ):
            render_brand_icon(size_px=28)
            ui.label(settings.APP_NAME).classes("text-lg font-semibold text-slate-200 tracking-tight")

        # Center: Nav links
        with ui.row().classes("items-center gap-1 max-[768px]:hidden"):
            ui.button("Dashboard", on_click=lambda: ui.navigate.to("/"), icon="dashboard", color=None).props(
                "flat no-caps dense"
            ).classes("text-slate-400 hover:text-white px-2.5 rounded-lg")

            if me.role == UserRole.ADMIN:
                ui.button("Admin Panel", on_click=lambda: ui.navigate.to("/admin/users"), icon="admin_panel_settings", color=None).props(
                    "flat no-caps dense"
                ).classes("text-slate-400 hover:text-white px-2.5 rounded-lg")

        # Right: Dice roller trigger + User menu
        with ui.row().classes("items-center gap-2"):
            build_dice_roller_trigger()
            username = me.username
            role = me.role.value

            with ui.button(icon="account_circle", color=None).props("flat round").classes("text-slate-300 hover:text-white"):
                with ui.menu().props("auto-close").classes("bg-[#1a1a28] border border-slate-700/80"):
                    with ui.column().classes("p-3 gap-1"):
                        ui.label(username).classes("font-semibold text-slate-200")
                        role_cls = (
                            "text-red-500"
                            if role == "admin"
                            else "text-amber-500"
                            if role == "premium"
                            else "text-emerald-500"
                        )
                        ui.label(role.upper()).classes(f"text-xs {role_cls}")
                    ui.separator()
                    ui.menu_item(
                        "Profile",
                        on_click=lambda: ui.navigate.to("/profile"),
                    ).props("dense")
                    async def _handle_logout():
                        # POST via browser fetch so the browser receives the
                        # HttpOnly Set-Cookie deletion without exposing a
                        # state-changing GET logout endpoint (CSRF hardening).
                        await ui.run_javascript(
                            "fetch('/api/auth/logout', {method: 'POST', credentials: 'same-origin'}).catch(() => {})",
                            timeout=5,
                        )
                        app.storage.user.clear()
                        ui.navigate.to("/login")

                    ui.menu_item(
                        "Logout",
                        on_click=_handle_logout,
                    ).props("dense")
