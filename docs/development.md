# Development

- [CLI reference](#cli-reference)
- [Data ingestion](#data-ingestion)
- [Database migrations](#database-migrations)
- [Running tests](#running-tests)

## CLI reference

### User management

```bash
python cli.py list-users
python cli.py create-user --username <name> --email <email> --password "<pass>" --role <admin|premium|standard>
python cli.py set-role --email <email> --role <admin|premium|standard>
python cli.py reset-password --email <email> --new-password "<pass>"
```

### Backups & restore

```bash
python cli.py backup [--output path.json] [--exclude-passwords]
python cli.py restore --input <file> [--mode {merge,replace}] [--dry-run] [--force] [--yes]
```

See [operations.md](operations.md) for the v6 backup schema and restore safety checks.

## Data ingestion

```bash
# Full ingest from bundled JSON catalogs under data/
python -m app.cli.ingest data/

# Ingest a custom homebrew catalog directory
python -m app.cli.ingest path/to/custom/
```

Ingest is idempotent (upserts by `(name, source, owner_id IS NULL)` with per-table preloaded name maps to minimize remote DB round-trips). All ten global lookup tables are supported by `app/cli/ingest.py`:

| Table | JSON kind(s) | Contents |
|-------|--------------|----------|
| `global_weapon` | `weapons` | Weapons across all supported systems |
| `global_armor` | `armor` | Armor (auto-extracts `base_ac`, `dex_cap`, `is_shield`) |
| `global_item` | `equipment`, `items` | Adventuring gear, containers, cyberware, consumables |
| `global_class` | `classes` | Classes & hit dice |
| `global_skill` | `skills` | System skills & specialties |
| `global_attribute` | `attributes` | Ability scores (`STR`–`CHA`, `VIG`, `TEC`, `PEO`, `AGI`, `WIL`, `LOG`) |
| `global_ability` | `abilities`, `shadow_amps` | Features, feats, talents, upgrades, Shadow Amps |
| `global_combat_maneuver` | `combat_maneuvers` | A5e / Voidrunner combat maneuvers |
| `global_spell` | `spells` | Spells, hacks, exploits, programs, psionic powers |
| `global_destiny` | `destinies` | A5e destinies |

The startup hook in `main.py` triggers auto-ingest only when any of the six core tables is empty. On an already-populated DB, click **Admin → Admin Panel → Reseed Global Data** or re-run `python -m app.cli.ingest data/`.

## Database migrations

```bash
alembic upgrade head                              # apply all migrations
alembic revision --autogenerate -m "description"  # generate a new migration
```

Alembic (`alembic/versions/`) owns schema creation for SQLite and PostgreSQL. Only the unit test suite (`tests/conftest.py`) uses `Base.metadata.create_all` on its ephemeral in-memory SQLite engine.

## Running tests

```bash
nox                                         # authoritative: clean-venv unit/integration tests (CI runs this)
nox -s e2e                                  # opt-in Playwright browser E2E suite (tests/e2e/)
python -m pytest tests/ -v                  # fast local unit/integration tests (skips tests/e2e/)
python -m pytest tests/ -v --cov            # with coverage report
python -m pytest tests/test_domains.py -v   # single file
python -m pytest tests/e2e/ -v              # browser E2E tests (requires requirements-e2e.txt + chromium)
```

Unit/integration tests run against in-memory SQLite with no `.env` or data ingest needed. Browser E2E tests under `tests/e2e/` are excluded from default `pytest tests/` runs via `pytest.ini` (`norecursedirs`) and boot an isolated `main.py` server against a temporary Alembic-migrated SQLite database.
