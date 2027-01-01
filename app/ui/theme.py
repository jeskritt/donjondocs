"""
AI Helper Docstring
Purpose: Provides reusable CSS classes, Color blocks, and HTML styling elements uniformly for all NiceGUI instances.
Interactions:
- Included on practically every `.py` file rendering UI. Sets up `ui.add_head_html`.
"""

"""Shared theme, layout, and styling for NiceGUI pages.

Provides a consistent look across all pages with dark mode,
modern typography, and a responsive layout system.
"""

from nicegui import app, ui


# Shared card/surface classes & inline styles across pages and sheet components.
SHEET_CARD_CLASSES = "bg-[#1a1a28] border border-slate-700/70 rounded-xl p-4 gap-3"
SHEET_TILE_CLASSES = "bg-[#141420] border border-slate-700/70 rounded-lg"
DIALOG_CARD_STYLE = (
    "background:#1a1a28;border:1px solid rgba(99, 102, 241, 0.45);"
    "border-radius:14px;box-shadow:0 24px 55px rgba(0, 0, 0, 0.55);"
)
DANGER_DIALOG_CARD_STYLE = (
    "background:#1a1a28;border:1px solid rgba(239, 68, 68, 0.45);"
    "border-radius:14px;box-shadow:0 24px 55px rgba(0, 0, 0, 0.55);"
)


def apply_auth_background():
    """Emit the shared .auth-bg gradient block used on login/register pages."""
    ui.add_css('''
        .auth-bg {
            min-height: 100vh;
            background: linear-gradient(135deg, #13131D 0%, #1a1a2e 50%, #16213e 100%);
            display: flex;
            align-items: center;
            justify-content: center;
        }
        .auth-bg::before {
            content: '';
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background:
                radial-gradient(ellipse at 20% 50%, rgba(79, 70, 229, 0.08) 0%, transparent 50%),
                radial-gradient(ellipse at 80% 20%, rgba(16, 185, 129, 0.05) 0%, transparent 50%);
            pointer-events: none;
        }
    ''')


# Color palette
COLORS = {
    "primary": "#4F46E5",       # Indigo-600
    "primary_dark": "#3730A3",  # Indigo-800
    "primary_light": "#818CF8", # Indigo-400
    "accent": "#10B981",        # Emerald-500
    "surface": "#1E1E2E",       # Dark surface
    "surface_light": "#2A2A3C", # Slightly lighter surface
    "bg": "#13131D",            # Deep background
    "text": "#E2E8F0",          # Slate-200
    "text_muted": "#94A3B8",    # Slate-400
    "danger": "#EF4444",        # Red-500
    "warning": "#F59E0B",       # Amber-500
}


def apply_global_styles():
    """Apply global Quasar brand palette, CSS styles, brand favicon, and font imports."""
    ui.colors(
        primary="#4F46E5",
        secondary="#0F766E",
        accent="#A855F7",
        positive="#10B981",
        negative="#EF4444",
        warning="#F59E0B",
        info="#0EA5E9",
        dark="#1a1a28",
        dark_page="#13131D",
    )

    ui.add_head_html('''
        <link rel="icon" type="image/svg+xml" href="/_static/donjon-tower.svg">
        <link rel="preconnect" href="https://fonts.googleapis.com">
        <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
        <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
        <link rel="stylesheet" href="/_static/vendor/homebrewery/phb.scoped.css">
    ''')

    ui.add_css('''
        :root {
            --primary: #4F46E5;
            --primary-dark: #3730A3;
            --primary-light: #818CF8;
            --accent: #10B981;
            --surface: #1E1E2E;
            --surface-light: #2A2A3C;
            --bg: #13131D;
            --text: #E2E8F0;
            --text-muted: #94A3B8;
            --danger: #EF4444;
            --warning: #F59E0B;
        }

        body {
            font-family: 'Inter', sans-serif !important;
            background-color: var(--bg) !important;
        }

        .nicegui-content {
            padding: 0 !important;
        }

        /* Auth card glassmorphism */
        .auth-card {
            background: rgba(30, 30, 46, 0.8) !important;
            backdrop-filter: blur(20px) !important;
            border: 1px solid rgba(79, 70, 229, 0.2) !important;
            border-radius: 16px !important;
            padding: 2.5rem !important;
            width: 100% !important;
            max-width: 420px !important;
            box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.5) !important;
        }

        /* Page content area */
        .page-content {
            padding: 2rem;
            max-width: 1200px;
            margin: 0 auto;
            width: 100%;
        }

        /* Stat card */
        .stat-card {
            background: #1a1a28 !important;
            border: 1px solid rgba(71, 85, 105, 0.55) !important;
            border-radius: 12px !important;
            padding: 1.25rem !important;
            transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease !important;
        }

        .stat-card:hover {
            transform: translateY(-2px) !important;
            border-color: rgba(99, 102, 241, 0.55) !important;
            box-shadow: 0 12px 28px -8px rgba(0, 0, 0, 0.45) !important;
        }

        /* Role badges */
        .role-badge {
            padding: 0.25rem 0.75rem;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }

        .role-admin { background: rgba(239, 68, 68, 0.15); color: #F87171; border: 1px solid rgba(239, 68, 68, 0.35); }
        .role-premium { background: rgba(245, 158, 11, 0.15); color: #FBBF24; border: 1px solid rgba(245, 158, 11, 0.35); }
        .role-standard { background: rgba(16, 185, 129, 0.15); color: #34D399; border: 1px solid rgba(16, 185, 129, 0.35); }

        /* Data table styling */
        .q-table__container {
            background: #1a1a28 !important;
            border-radius: 12px !important;
            border: 1px solid rgba(71, 85, 105, 0.55) !important;
        }
        .q-table thead th {
            color: #94A3B8 !important;
            font-size: 0.72rem !important;
            font-weight: 600 !important;
            text-transform: uppercase !important;
            letter-spacing: 0.05em !important;
        }
        .q-table tbody tr:hover {
            background: rgba(79, 70, 229, 0.08) !important;
        }
        .q-notification .q-btn {
            color: #FFFFFF !important;
        }

        /* Subtle dark scrollbars */
        ::-webkit-scrollbar {
            width: 8px;
            height: 8px;
        }
        ::-webkit-scrollbar-track {
            background: rgba(15, 23, 42, 0.35);
        }
        ::-webkit-scrollbar-thumb {
            background: rgba(100, 116, 139, 0.45);
            border-radius: 4px;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: rgba(129, 140, 248, 0.65);
        }

        /* Q-Uploader icon override */
        .q-uploader__header-content .q-btn:first-of-type .q-icon {
            visibility: hidden;
            position: relative;
        }
        .q-uploader__header-content .q-btn:first-of-type .q-icon::after {
            content: "upload";
            visibility: visible;
            font-family: "Material Icons";
            position: absolute;
            left: 50%;
            top: 50%;
            transform: translate(-50%, -50%);
        }

        /* Responsive */
        @media (max-width: 768px) {
            .auth-card {
                margin: 1rem !important;
                padding: 1.5rem !important;
            }
            .page-content {
                padding: 1rem;
            }
        }

        /* donjondocs-specific overrides on the vendored PHB stylesheet.
           phb.scoped.css still imposes printed-page geometry (US-Letter
           width/height, 2 columns, fixed column-width) — fine for the
           homebrewery web app that simulates a book page, but it clips
           our markdown to "page one" inside the Allies/Notes cards.
           Restore natural block flow here while keeping PHB typography. */
        .phb {
            width: auto !important;
            height: auto !important;
            min-height: 0 !important;
            column-count: 1 !important;
            -webkit-column-count: 1 !important;
            -moz-column-count: 1 !important;
            column-width: auto !important;
            -webkit-column-width: auto !important;
            -moz-column-width: auto !important;
            overflow: visible !important;
            padding: 1rem 1.25rem !important;
            margin: 0 !important;
            /* PHB CSS sets a parchment background but never a body color —
               upstream relies on <body> inheriting from the host page.
               In our dark-mode app the markdown root inherits white, which
               is unreadable on cream. Set the canonical PHB body brown so
               descendants without their own color rule (paragraphs, list
               items, table cells, blockquotes) render against parchment. */
            color: #322C25 !important;
        }
        .phb h1, .phb h2, .phb h3, .phb h4, .phb h5 {
            column-span: none !important;
            -webkit-column-span: none !important;
        }

        /* Opt-in two-column variant for the Creature Catalog. A creature
           row with `columns == 2` gets `.phb.phb-cols-2` on its markdown
           wrapper. Because `.phb` has `height: auto`, CSS `column-fill` MUST
           be `balance` (not upstream's `auto`), otherwise everything stays
           stacked in column 1. For Homebrewery stat-block blockquotes
           (`hr + blockquote`), we span the gold-bordered box across the full
           card width and split the stat block's interior into two balanced
           columns — matching official 2-column Monster Manual / A5e layouts. */
        .phb.phb-cols-2 {
            column-count: 2 !important;
            -webkit-column-count: 2 !important;
            -moz-column-count: 2 !important;
            column-width: auto !important;
            -webkit-column-width: auto !important;
            -moz-column-width: auto !important;
            column-fill: balance !important;
            -moz-column-fill: balance !important;
            column-gap: 1.5rem !important;
        }
        .phb.phb-cols-2 > h1, .phb.phb-cols-2 > h2 {
            column-span: all !important;
            -webkit-column-span: all !important;
        }
        .phb.phb-cols-2 hr + blockquote {
            column-span: all !important;
            -webkit-column-span: all !important;
            column-count: 2 !important;
            -webkit-column-count: 2 !important;
            -moz-column-count: 2 !important;
            column-width: auto !important;
            -webkit-column-width: auto !important;
            -moz-column-width: auto !important;
            column-fill: balance !important;
            -moz-column-fill: balance !important;
            column-gap: 1.5rem !important;
            break-inside: auto !important;
            -webkit-column-break-inside: auto !important;
            overflow: visible !important;
        }
        .phb.phb-cols-2 hr + blockquote h2 {
            column-span: none !important;
            -webkit-column-span: none !important;
        }
        .phb.phb-cols-2 hr + blockquote h3 {
            break-after: avoid !important;
            -webkit-column-break-after: avoid !important;
        }
        @media (max-width: 768px) {
            .phb.phb-cols-2,
            .phb.phb-cols-2 hr + blockquote {
                column-count: 1 !important;
                -webkit-column-count: 1 !important;
                -moz-column-count: 1 !important;
            }
        }

        /* Floating non-blocking pop-up dice roller */
        .dice-tray-popup {
            position: fixed !important;
            bottom: 1rem !important;
            right: 1rem !important;
            z-index: 2500 !important;
            width: 400px !important;
            max-width: calc(100vw - 1.5rem) !important;
            max-height: calc(100vh - 5rem) !important;
            background: rgba(22, 22, 36, 0.98) !important;
            backdrop-filter: blur(14px) !important;
            border: 1px solid rgba(99, 102, 241, 0.45) !important;
            border-radius: 14px !important;
            box-shadow: 0 24px 55px rgba(0, 0, 0, 0.72), 0 0 0 1px rgba(255, 255, 255, 0.04) !important;
            display: flex !important;
            flex-direction: column !important;
            overflow: hidden !important;
            padding: 0 !important;
        }
        .dice-die-tile {
            position: relative;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            padding: 0.4rem 0.15rem 0.25rem;
            border-radius: 8px;
            background: linear-gradient(180deg, #27273c 0%, #1b1b2b 100%);
            border: 1px solid rgba(148, 163, 184, 0.22);
            cursor: pointer;
            user-select: none;
            transition: transform 0.1s ease, border-color 0.15s ease, background 0.15s ease;
        }
        .dice-die-tile:hover {
            border-color: rgba(129, 140, 248, 0.75);
            background: linear-gradient(180deg, #31314d 0%, #222238 100%);
            transform: translateY(-1px);
        }
        .dice-die-tile:active {
            transform: scale(0.96);
        }
        .dice-die-tile.is-active {
            border-color: rgba(249, 115, 22, 0.85);
            box-shadow: 0 0 0 1px rgba(249, 115, 22, 0.25);
        }
        .dice-count-badge {
            position: absolute;
            top: -8px;
            left: 50%;
            transform: translateX(-50%);
            min-width: 20px;
            height: 17px;
            padding: 0 5px;
            border-radius: 5px;
            background: #EA580C;
            color: #FFFFFF;
            font-size: 0.68rem;
            font-weight: 700;
            line-height: 17px;
            text-align: center;
            box-shadow: 0 2px 6px rgba(0, 0, 0, 0.45);
            pointer-events: none;
        }
        .dice-roll-chip {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            min-width: 24px;
            height: 22px;
            padding: 0 5px;
            border-radius: 5px;
            font-family: 'JetBrains Mono', monospace;
            font-size: 0.75rem;
            font-weight: 600;
            line-height: 1;
        }
    ''')


def role_badge_html(role: str) -> str:
    """Generate HTML for a role badge."""
    return f'<span class="role-badge role-{role}">{role}</span>'


def notify_error(message: str):
    """Show an error notification."""
    ui.notify(message, type="negative", position="top", close_button=True)


def notify_success(message: str):
    """Show a success notification."""
    ui.notify(message, type="positive", position="top", close_button=True)
