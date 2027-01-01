"""
AI Helper Docstring
Purpose: The universal collapsing left UI bar tracking app locations (Home, Characters, Creatures, System Library, Combat Tracker, Domains, Admin views). Quasar drawer in mini-mode hides labels and shrinks to icons-only; the user's collapse preference persists in the database via `User.preferences["sidebar_collapsed"]`.
Interactions:
- Connects tightly via routing paths natively via NiceGUI navigation functions.
- Reads `current_user_preferences()["sidebar_collapsed"]` (loaded in `AuthMiddleware` with zero extra per-page queries) and writes updates via `update_user_preferences()`.
"""

"""Side navigation component."""

from nicegui import context as nicegui_context, ui

from app.services.session import service_session
from app.services.user_service import update_user_preferences
from app.user_roles import UserRole
from app.ui.auth import current_user_context, current_user_preferences


def build_sidebar():
    """Build the left navigation drawer.

    The drawer renders in Quasar mini-mode when
    `User.preferences["sidebar_collapsed"]` is True: width collapses to ~56px,
    icons remain visible, labels hide. Toggle button at the top persists the
    preference to the DB and re-renders the drawer body in place.
    """
    me = current_user_context()
    prefs = current_user_preferences()
    collapsed = bool(prefs.get("sidebar_collapsed", False))
    try:
        current_path = str(nicegui_context.client.request.url.path or "/")
    except Exception:
        current_path = ""

    # Mini-mode width tuned so each icon button still centres cleanly. The
    # `mini` prop alone collapses the drawer; we also set the width prop so
    # the parchment-light Material icons sit comfortably.
    drawer_props = "bordered"
    if collapsed:
        drawer_props += " mini mini-to-overlay=false width=56"
    with ui.left_drawer(value=True).props(drawer_props).classes("p-2").style(
        "background: rgba(19, 19, 29, 0.98); border-right: 1px solid rgba(79, 70, 229, 0.15);"
    ) as drawer:
        # Toggle button — chevron flips with state.
        toggle_icon = "chevron_right" if collapsed else "chevron_left"

        async def _toggle_sidebar():
            new_val = not bool(prefs.get("sidebar_collapsed", False))
            prefs["sidebar_collapsed"] = new_val
            try:
                async with service_session() as session:
                    await update_user_preferences(
                        session, me.id, {"sidebar_collapsed": new_val},
                    )
            except Exception:
                pass
            ui.navigate.reload()  # cleanest way to re-render with new Quasar props

        toggle_btn = ui.button(
            icon=toggle_icon,
            on_click=_toggle_sidebar,
            color=None,
        ).props("flat round dense").classes("ml-auto mb-2 text-slate-400")
        toggle_btn.tooltip("Expand sidebar" if collapsed else "Collapse sidebar")

        if not collapsed:
            ui.label("Navigation").classes("text-[11px] font-semibold mb-2 px-2 uppercase tracking-wider text-slate-500")

        # Main nav. Order matters — Creatures, Monster Forge, Combat Tracker & Domains sit under Characters.
        _nav_item("Dashboard", "/", "dashboard", collapsed, current_path == "/")
        _nav_item(
            "Characters",
            "/characters",
            "groups",
            collapsed,
            current_path == "/characters" or current_path.startswith("/character/"),
        )
        _nav_item(
            "New Character",
            "/sheet/new",
            "post_add",
            collapsed,
            current_path == "/sheet/new",
        )
        _nav_item(
            "Creatures",
            "/creatures",
            "pets",
            collapsed,
            current_path == "/creatures" or (current_path.startswith("/creatures/") and not current_path.startswith("/creatures/forge")),
        )
        _nav_item(
            "Monster Forge",
            "/creatures/forge",
            "auto_fix_high",
            collapsed,
            current_path.startswith("/creatures/forge"),
        )
        _nav_item(
            "System Library",
            "/library",
            "auto_stories",
            collapsed,
            current_path.startswith("/library"),
        )
        _nav_item(
            "Combat Tracker",
            "/combat",
            "sports_martial_arts",
            collapsed,
            current_path.startswith("/combat"),
        )
        _nav_item(
            "Domains",
            "/domains",
            "fort",
            collapsed,
            current_path.startswith("/domains"),
        )

        ui.separator().classes("my-3 bg-slate-800")
        if not collapsed:
            ui.label("Account").classes("text-[11px] font-semibold mb-2 px-2 uppercase tracking-wider text-slate-500")
        _nav_item("Profile", "/profile", "person", collapsed, current_path == "/profile")

        # Admin section
        if me.role == UserRole.ADMIN:
            _nav_item("Admin Panel", "/admin/users", "admin_panel_settings", collapsed, current_path.startswith("/admin"))

    return drawer


def _nav_item(label: str, path: str, icon: str, collapsed: bool, active: bool = False):
    """Create a navigation item button with active-route highlighting.

    In collapsed mode the label is hidden and the icon centres in the narrow drawer.
    """
    btn_label = "" if collapsed else label
    align_cls = "justify-center" if collapsed else "justify-start"
    state_cls = (
        "bg-indigo-600/20 text-indigo-200 border border-indigo-500/40 font-semibold"
        if active
        else "text-slate-300 hover:bg-slate-800/70 hover:text-white"
    )
    btn = ui.button(
        btn_label,
        on_click=lambda: ui.navigate.to(path),
        icon=icon,
        color=None,
    ).props("flat no-caps align=left").classes(
        f"w-full {align_cls} {state_cls} rounded-lg px-2.5 py-1.5 mb-0.5 transition-colors"
    )
    if collapsed:
        # When the label is empty Quasar still shows a tooltip on hover.
        btn.tooltip(label)
