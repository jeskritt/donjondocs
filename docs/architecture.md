# Architecture

- [Stack](#stack)
- [Layer overview](#layer-overview)
- [Request lifecycle](#request-lifecycle)
- [Character-sheet rendering & optimistic persistence](#character-sheet-rendering--optimistic-persistence)
- [Creature Catalog](#creature-catalog)
- [Combat Tracker & Encounter Builder](#combat-tracker--encounter-builder)
- [Domains Tracker (Bastions, Strongholds & Towns)](#domains-tracker-bastions-strongholds--towns)
- [Markdown sanitization & static assets](#markdown-sanitization--static-assets)
- [Database migrations & seeding](#database-migrations--seeding)

## Stack

- **FastAPI** — REST API surface (`/api/*`)
- **NiceGUI 4** — server-rendered reactive UI (`/`, `/characters`, `/character/{id}`, `/creatures`, `/combat`, `/domains`, `/admin/users`)
- **SQLAlchemy 2 async ORM + Alembic** — SQLite (`aiosqlite`) in dev, PostgreSQL (`asyncpg` / Supabase PgBouncer) in production
- **Pydantic v2** — schema validation for character blobs, combat state, domain stat pills, and API payloads
- **JWT HttpOnly cookie + NiceGUI `app.storage.user`** — dual auth backed by the same `users` table

## Layer overview

```mermaid
flowchart LR
  M["app/models\n(SQLAlchemy ORM)"] --> S["app/schemas\n(Pydantic v2)"]
  S --> SV["app/services\n(Business logic & RBAC)"]
  SV --> A["app/api\n(Thin REST routes)"]
  SV --> U["app/ui/pages & components\n(NiceGUI 4)"]
  S --> B["app/builders\n(Pure view models)"]
  U --> B
```

Enforced by `tests/test_phase2_layering.py`:
- Models never import from services or schemas.
- Schemas never import from services.
- Services own all DB writes and authorization (`UserContext`), raising `ServiceError` subclasses mapped centrally by `service_error_handler` (`app/services/_errors.py`).
- `app/ui/` never imports `sqlalchemy`, `app.cli`, or private `app.services._*` symbols.

## Request lifecycle

```mermaid
sequenceDiagram
  participant C as Client
  participant TH as TrustedHostMiddleware
  participant RL as SlowAPI (rate limit)
  participant AM as AuthMiddleware
  participant SH as SecurityHeadersMiddleware
  participant R as Route / UI handler
  participant SV as Service
  participant DB as DB

  C->>TH: HTTP request
  TH->>RL: Host check passes
  RL->>AM: Under rate limit
  AM-->>C: 302 /login if NiceGUI page & unauthenticated
  AM->>SH: Passes (API uses JWT Depends)
  SH->>R: Forward
  R->>SV: Call service fn with UserContext
  SV->>DB: Authorized query / mutation
  DB-->>SV: Rows
  SV-->>R: Domain DTO / ORM object
  R-->>SH: Response
  SH-->>C: Response + CSP/HSTS/security headers
```

Public allow-list (`app/ui/middleware.py`): `/login`, `/register`, plus prefixes `/_nicegui`, `/api/`, `/_static`.

## Character-sheet rendering & optimistic persistence

A character's core state lives in `characters.character_data` (JSON), validated via `app/schemas/registry.py::parse_character(style, data)`:
- **5e family** (`DND5E`, `DND5E_2024`, `A5E`, `UM5`, `VOIDRUNNER`, `SHADOWDARK`, `GENEFUNK`, `CARBON`) shares `Character` (`app/schemas/char_sheet_specific.py`), `BaseSheetBuilder` subclasses (`app/builders/`), and `app/ui/components/sheet/*`.
- **Shadowrun: Anarchy 2.0** (`SHADOWRUN_ANARCHY_2`) uses its own dedicated schema (`app/schemas/shadowrun_anarchy.py::AnarchyCharacter`), pure builder (`ShadowrunAnarchyBuilder`), and cards (`app/ui/components/sheet_anarchy/*`).
- **Draw Steel** (`DRAW_STEEL`) uses `DrawSteelCharacter` (`app/schemas/draw_steel.py`), `DrawSteelBuilder`, `app/ui/components/sheet_draw_steel/*`, and the shared modular Card System (`global_cards` / `character_cards`, `CardSystemConfig`).
- **Daggerheart** (`DAGGERHEART`, Core + Hope & Fear / SRD 2.0) uses `DaggerheartCharacter` (`app/schemas/daggerheart.py`), `DaggerheartBuilder`, `app/ui/components/sheet_daggerheart/*`, and the shared modular Card System (`loadout` [max 5] / `vault` / `active` zones + scoped DPCGL attribution footer).

```mermaid
flowchart LR
  CR["CharacterRecord\n(character_data JSON)"] -->|parse_character| CS["Character / Anarchy / DrawSteel / Daggerheart"]
  CS --> GB["get_builder(cs)"]
  GB --> VD["view_data dict"]
  VD --> R["@ui.refreshable cards"]
```

- **Refresh-all save path (`app/ui/pages/character_sheet.py`):** `@ui.refreshable` handles register via `_track()` into `data_refresh_fns` and `style_refresh_fns`. Mutations go through `_save(updates)`, which updates memory immediately, refreshes dependent cards, and queues a coalesced write through **`DebouncedSaver`** (`app/ui/debounced_saver.py` — 400 ms debounce, 2 s max wait, disconnect flush, inline `Saving… / Saved / Retry` pill, and `flush_pending_saver` barrier so immediate `F5` reloads never see stale DB rows).
- **Page tabs (Character / [Cards] / Allies & Stat Blocks / Notes):** Card-driven systems (Draw Steel, Daggerheart) mount a declarative Cards tab backed by `global_cards` / `character_cards` (`app/schemas/card_systems.py`, `app/services/card_service.py`, `app/ui/components/cards/*`, and `/cards`). Allies (`character_allies`) and Notes (`character_notes`) live in their own relational tables (`ally_service.py`, `note_service.py`) and render Markdown with an optional `.phb` parchment toggle persisted in `app.storage.user["phb_style"]`.
- **Import / Export:** Versioned JSON envelope (`EXPORT_VERSION = 8` in `app/services/character_io.py`) including `character_data`, `allies`, `notes`, and `cards` with an automatic migration chain for older exports.

## Creature Catalog

Independent user-owned stat blocks at `/creatures` and `/creatures/{id}` (`app/models/creature.py`, `app/services/creature_service.py`, `app/services/creature_parser.py`, `app/services/creature_io.py`):
- Visibility predicate: `(is_public == True) OR (owner_id == me)` — public creatures are read-only for peers, editable only by owner/admin.
- Supports Monster (5e), A5e Monster, Cyberpunk 5e NPC (DR), Shadowdark Monster, Vehicle, and Shadowrun Threat templates, 1- or 2-column `.phb` rendering, stat-block metadata parsing (including inline Shadowdark `AC/HP/D/LV` blocks), and copy/import (both always reset `is_public = False`).

## Combat Tracker & Encounter Builder

GM-owned encounter management at `/combat`, `/combat/{id}`, and `/combat/statblock/{encounter_id}/{combatant_id}`:
- **Tables:** `combat_encounter_groups` (Adventure folders) and `combat_encounters` (`state_data` JSON validated by `CombatEncounterState` in `app/schemas/combat.py`).
- **Landing (`/combat`):** Collapsible Adventure Groups, cross-group drag-and-drop reordering, search/system filters, and single-encounter or full Adventure Pack JSON export/import (`combat_io.py`).
- **Workspace (`/combat/{id}`):** New/copied/duplicated encounters default to **Setup Mode** (`?mode=setup`); opening existing encounters defaults to **Play Mode**. Supports a live multi-system **Combat Difficulty Calculator** (`app/services/combat_difficulty.py`, `app/ui/components/combat/difficulty_panel.py`, `GET /api/combat/{id}/difficulty`) covering D&D 2014 (DMG & Xanathar's), D&D 2024 (SRD 5.2), Level Up: A5e / Voidrunner (MoMe + MoMe II Elite/Horde/Heroic + Allies), Forge of Foes (Lazy Benchmark), and Shadowdark (1:1 Monster LV) with 5e cross-calculator switching, auto-parsed PC levels / CRs / roles, Hidden Wave toggling, and per-combatant `Auto | Party | Enemy | Exclude` overrides (hidden for SRA2). Also supports Keep rosters & **Copy Keeps Only**, hidden wave staging, grouped initiative turns, auto-expiring conditions, Bloodied/Concentration DC alerts, 5e HP and SRA2 wound monitors, drag-to-reorder turn list, and `DebouncedSaver` persistence.

## Domains Tracker (Bastions, Strongholds, Towns & MCDM)

Shared campaign-asset tracking sheets at `/domains` and `/domains/{domain_id}` supporting **D&D 2024 Bastions**, **Level Up A5e Strongholds**, **Organic Towns Settlements**, **MCDM: Strongholds & Followers**, **MCDM: Kingdoms & Warfare**, and **Custom Domains**:
- **Normalized tables (`app/models/domain.py`):** `domains` (header + customizable `header_stats` pills + `visibility` + `version`), `domain_card_groups` (collapsible & custom card groups with `name`, `icon`, `sort_order`), `domain_cards` (individual feature/building/follower/unit rows with nullable `group_id` FK `ON DELETE SET NULL`, `category`, `level`, `cost`, `upkeep`, `quantity`, `status`, `body_md`, `sort_order`, `version`), and `domain_shares` (per-user `view`/`edit` invites).
- **4-tier permissions (`app/services/domain_service.py`):** Orthogonal `visibility` (`private` | `public_view`) + per-user `domain_shares` (`view` | `edit`), resolving cleanly to `owner` / `edit` / `view` / `none`.
- **3-layer conflict-free collaboration:**
  1. **Row-level isolation:** Separate `domain_cards` and `domain_card_groups` rows mean concurrent editors working on different cards or moving cards between groups never collide.
  2. **Atomic Optimistic Concurrency Control (`version`):** Conditional `UPDATE ... WHERE id = :id AND version = :expected_version` raises `DomainConflictError` (`HTTP 409`) with the latest server row, opening a side-by-side **Conflict Resolution Dialog** (`conflict_dialog.py`). Counter stat `+/-` adjustments use targeted retry-safe updates (`adjust_domain_stat`).
  3. **Live in-process sync & soft presence (`app/ui/domain_sync.py`):** Broadcasts card and group mutations to other open NiceGUI tabs and shows live `"Live: <users>"` and per-card `"Editing: <user>"` badges, automatically cleaned up on `client.on_disconnect`.
- **Templates & I/O:** Starter sheets (including seeded card groups) & quick-add Markdown card templates (including MCDM Warfare Unit stat tables) live in `app/services/domain_templates.py`; single-domain export/import lives in `app/services/domain_io.py` (`DOMAIN_EXPORT_VERSION = 2`, backward-compatible with v1).

## Markdown sanitization & static assets

- **Server-side Markdown sanitization (`app/services/markdown_sanitize.py`):** Every user-authored Markdown block passes `sanitize=sanitize_markdown_html` (`nh3` strict tag/attribute allowlist) via `render_markdown` / `render_plain_markdown`, stripping `<script>`, `<form>`, `<input>`, `<svg>`, and external `<img>` beacons on shared surfaces.
- **Static assets (`app/static/`, mounted at `/_static`):**
  - `app/static/donjon-tower.svg` + `app/ui/components/brand_icon.py` — custom crenulated tower brand mark & browser favicon.
  - `app/static/vendor/homebrewery/phb.scoped.css` — `.phb`-scoped derivative of `phb.standalone.css` generated by `scope_phb_css.py` so upstream CSS resets never leak globally (see `THIRD_PARTY_LICENSES.md`).

## Database migrations & seeding

- **Alembic (`alembic/versions/`):** Owns schema creation and upgrades across SQLite and PostgreSQL (`alembic upgrade head`). Only the unit test suite (`tests/conftest.py`) uses `Base.metadata.create_all`.
- **Rulebook catalog seeding (`app/cli/ingest.py`):** All eleven `global_*` lookup tables (including `global_cards`) load from JSON catalogs in `data/`. Startup auto-ingest runs only on an empty database; subsequent updates use **Admin → Admin Panel → Reseed Global Data** or `python -m app.cli.ingest data/`.
