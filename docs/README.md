# DonjonDocs Documentation

Reference docs for DonjonDocs — a self-hosted FastAPI + NiceGUI tabletop companion app for Character Sheets, Creature Catalog, Combat Tracker, and Domains.

Audience: Contributors, self-hosters, and AI assistants onboarding to the codebase.

## Index

| Doc | Topic |
| --- | --- |
| [architecture.md](architecture.md) | Layer stack, request lifecycle, character sheets, Creature Catalog, Combat Tracker, Domains, DebouncedSaver |
| [database.md](database.md) | Tables, FK relationships, ER diagram, character/combat/domain schemas |
| [deployment.md](deployment.md) | Local setup, env vars, Alembic migrations, Render + Supabase guide, self-hosting |
| [development.md](development.md) | CLI reference, JSON catalog ingestion, migrations, pytest & Playwright E2E |
| [dependencies.md](dependencies.md) | Component module graph & pip-tools lockfile workflow |
| [nicegui.md](nicegui.md) | NiceGUI 4 conventions, `DebouncedSaver`, `DomainSyncHub`, `defer_load`, sanctioned exceptions |
| [operations.md](operations.md) | Backup & restore CLI (v6 format), Admin Panel backups, production rehearsal |
| [rbac.md](rbac.md) | Roles, auth flow, service-layer RBAC, Domains 4-tier sharing matrix |
| [gallery.md](gallery.md) | Visual screenshot gallery across rule systems, Combat Tracker, Domains, and Admin Panel |

## Conventions

- Mermaid diagrams are fenced as ` ```mermaid ` so GitHub renders them inline.
- Each doc is self-contained with a TOC at the top.
- Code references use `path:line` form (e.g., `app/services/domain_service.py:52`).
