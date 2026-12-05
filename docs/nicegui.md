# NiceGUI conventions

Distilled from NiceGUI's official LLM reference (<https://nicegui.io/llms.txt>). This doc keeps the rules that matter in *this* codebase plus repo-specific primitives and sanctioned exceptions.

- [Core rules](#core-rules)
- [Storage scopes](#storage-scopes)
- [Repo-specific patterns](#repo-specific-patterns)
- [Sanctioned exceptions](#sanctioned-exceptions)
- [Known notes](#known-notes)

## Core rules

- **Python-first.** Use the `ui.*` API, `.classes()` (Tailwind/Quasar utilities), `.props()` (Quasar props), and bindings before raw CSS/JS.
- **No virtual DOM.** Deleting an element destroys its Vue component and loses focus/scroll state. Update in place (`.set_text()`, `.set_value()`, bindings) or wrap volatile sections in `@ui.refreshable`.
- **`@ui.page` runs once per page load.** Drive updates via `@ui.refreshable`, bindings, or direct element mutation.
- **Module-level state is process-wide.** Per-user preferences belong in `app.storage.user`; per-tab state belongs inside the `@ui.page` closure or page `state` dict. Module-level registries are only allowed for intentional process-wide coordination (e.g., `DebouncedSaver` pending-write barriers and `DomainSyncHub` collaborative rooms, both keyed cleanly and disposed on disconnect).
- **Never block the shared event loop.** All DB I/O is async; use `nicegui.background_tasks.create()` (not bare `asyncio.create_task()`) for fire-and-forget work.

## Storage scopes

| Scope | Lifetime | Audience | Used here for |
| --- | --- | --- | --- |
| local var in `@ui.page` | until reload | one session | per-render working state |
| page `state` dict | until reload | one session | active tab/filters surviving refreshes |
| `app.storage.client` | lost on reload | one connection | — |
| `app.storage.tab` | survives reload | one browser tab | — |
| `app.storage.user` | until cookie expires | per user | `phb_style`, `sidebar_collapsed`, auth session (`authenticated`) |
| `app.storage.general` | persistent on disk | all users | — |
| module-level registry | server restart | all users (keyed) | `_ACTIVE_SAVERS` (`debounced_saver.py`), `domain_sync_hub` (`domain_sync.py`) |

## Repo-specific patterns

- **The "refresh-all" save path (`character_sheet.py`).** `@ui.refreshable` card handles are collected via `_track()` into `data_refresh_fns` (iterated by `_save`/`_apply_rest`) and `style_refresh_fns` (those plus Allies/Notes, iterated by `_toggle_phb`). Always route character mutations through `_save`.
- **Optimistic debounced persistence (`app/ui/debounced_saver.py`).** Rapid edits in `character_sheet.py` and `combat.py` paint immediately in memory and coalesce into a single DB write via `DebouncedSaver` (400 ms debounce, 2 s max wait, disconnect flush, inline `build_save_status_pill` badge, and `flush_pending_saver` barrier so immediate `F5` reloads never read stale DB state).
- **Deferred async load (`app/ui/async_helpers.py::defer_load`).** Never use raw `ui.timer(0, fn, once=True)` — under NiceGUI 3.12+/4, a slot-bound one-shot timer raises `RuntimeError('The parent slot of the element has been deleted.')` on disconnect. Use `defer_load(callback)` and enter `with client:` if your callback calls slot-dependent helpers like `ui.page_title(...)` or `ui.notify(...)`.
- **Dialogs opened from inside `@ui.refreshable` panels.** Attach modals to the page root (`with nicegui_context.client.content, ui.dialog() as dlg:`) whenever a background refresh (e.g., an inline save or a live `DomainSyncHub` event) might rebuild the triggering container while the dialog is open.
- **Collaborative live sync (`app/ui/domain_sync.py::domain_sync_hub`).** Process-local pub/sub keyed by `domain_id`, auto-unsubscribed on `client.on_disconnect`, broadcasting mutations and per-card soft editing indicators across open tabs.
- **Drag-to-reorder (`app/ui/components/sheet/reorder_ui.py`).** Uses NiceGUI 4 `make_sortable()` via `render_drag_handle`, `render_sort_menu`, `wire_sortable_list`, and `wire_cross_container_sortable` across 5e sheets, SRA2 sheets, Combat Encounters, and Domains cards.
- **Server-side Markdown sanitization (`app/services/markdown_sanitize.py`).** Always render user-authored Markdown through `render_markdown` / `render_plain_markdown` (`app/ui/components/sheet/helpers.py`), which passes `sanitize=sanitize_markdown_html` (`nh3` strict allowlist).
- **Scoped third-party CSS.** Vendored stylesheets (Homebrewery PHB CSS under `app/static/vendor/homebrewery/`) are scoped via `scope_phb_css.py` so only `.phb`-prefixed rules load globally.

## Sanctioned exceptions

- **`ui.run_javascript()` for auth.** `app/ui/pages/{login,register,profile}.py` and `app/ui/components/header.py` use browser `fetch()` so the browser sets/clears the HttpOnly JWT cookie.
- **`ui.add_head_html(...)` in `app/ui/theme.py`** injects font `<link>` tags and the scoped PHB stylesheet link. Global CSS uses `ui.add_css(...)`.

## Known notes

- `ui.tab_panels` defaults to `keep_alive=True` in NiceGUI 4.
- Pass `color=None` on flat `ui.button` elements styled with Tailwind classes so Quasar's default `primary` color does not override them.
- Use `.set_visibility(...)` (`toggle_element_display`) rather than `.style('display: none')` for show/hide toggles.
