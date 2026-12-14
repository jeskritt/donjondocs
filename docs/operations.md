# Operations

- [Backup & Restore](#backup--restore)
  - [What's in a backup](#whats-in-a-backup)
  - [Backup file format](#backup-file-format)
  - [Creating a backup (Web Admin Panel & CLI)](#creating-a-backup-web-admin-panel--cli)
  - [Backing up a remote DB from a local machine](#backing-up-a-remote-db-from-a-local-machine)
  - [Restoring from a backup](#restoring-from-a-backup)
  - [Schema-version safety](#schema-version-safety)
  - [Production rehearsal](#production-rehearsal)

## Backup & Restore

DonjonDocs provides full JSON snapshotting and atomic restore for all **user-owned data**. Backups can be downloaded from the Admin Panel (`/admin/users`) or generated from the CLI (`cli.py backup`); restores are CLI-only (`cli.py restore`) for safety.

> **Security warning:** Full backups contain hashed passwords — treat them as secrets (encrypt, store off-server, never commit to Git). Use `--exclude-passwords` (or the Admin UI default checkbox) when you want a credential-free snapshot.

### What's in a backup

| Included | Excluded |
|---|---|
| All rows of `users` (with optional `hashed_password` omission) | — |
| All rows of `characters` (`character_data` migrated to `EXPORT_VERSION = 7`) | — |
| All rows of `character_allies` and `character_notes` (`BACKUP_VERSION >= 2`) | — |
| All rows of `creatures` including `is_public` & `columns` (`BACKUP_VERSION >= 3`) | — |
| All rows of `combat_encounters` (`BACKUP_VERSION >= 4`) and `combat_encounter_groups` (`BACKUP_VERSION >= 5`) | — |
| All rows of `domains`, `domain_cards`, and `domain_shares` (`BACKUP_VERSION >= 6`) plus `domain_card_groups` (`BACKUP_VERSION >= 7`) | — |
| User-owned rows in all ten `global_*` tables (`owner_id IS NOT NULL`) | Seeded rulebook data (`owner_id IS NULL`) — reproducible from `data/` via **Admin → Reseed Global Data** or `python -m app.cli.ingest data/`. |

### Backup file format

```json
{
  "backup_version": 7,
  "exported_at": "2026-12-06T12:00:00+00:00",
  "alembic_revision": "d4e5f6a7b8c9",
  "character_data_version": 7,
  "includes_passwords": true,
  "users":      [ /* User rows */ ],
  "characters": [ /* CharacterRecord rows */ ],
  "user_globals": {
    "global_ability": [], "global_attribute": [], "global_class": [],
    "global_skill": [], "global_item": [], "global_weapon": [],
    "global_armor": [], "global_combat_maneuver": [], "global_spell": [],
    "global_destiny": []
  },
  "character_addons": {
    "character_allies": [ /* CharacterAlly rows */ ],
    "character_notes":  [ /* CharacterNote rows */ ]
  },
  "creatures": [ /* Creature rows */ ],
  "combat_encounter_groups": [ /* CombatEncounterGroup rows */ ],
  "combat_encounters": [ /* CombatEncounter rows */ ],
  "domains": [ /* DomainSheet rows */ ],
  "domain_card_groups": [ /* DomainCardGroup rows */ ],
  "domain_cards": [ /* DomainCard rows */ ],
  "domain_shares": [ /* DomainShare rows */ ]
}
```

Older backups (v1–v6) remain backward-compatible — missing buckets default to empty lists.

- `alembic_revision` is read from `alembic_version`. Restore rejects mismatched revisions unless `--force` is passed.
- `character_data_version` is the character JSON schema version (currently `7`). All character blobs, combat `state_data`, and domain `header_stats` are pre-validated before any DB writes occur.

### Creating a backup (Web Admin Panel & CLI)

- **Admin Panel (`/admin/users`):** Admins can download a backup directly from the browser. The action requires admin password re-entry, is rate-limited (2/hour), audit-logged, and defaults to **Exclude password hashes** checked.
- **CLI:**
  ```bash
  python cli.py backup                                      # writes ./backups/donjondocs-<UTC>.json
  python cli.py backup --exclude-passwords                  # omits password hashes
  python cli.py backup --output /secure/path/prod.json      # custom output path
  ```

When restoring a passwordless backup (`includes_passwords: false`), `MERGE` preserves existing password hashes on updated users, while newly inserted users receive `LOCKED_PASSWORD_SENTINEL` until an admin runs `reset-password`.

### Backing up a remote DB from a local machine

Set `DATABASE_URL` in your shell before invoking `cli.py backup`:

```powershell
# PowerShell: use single quotes so $, ?, @ are not interpreted
$env:DATABASE_URL = 'postgresql+asyncpg://postgres.<ref>:<password>@aws-1-ca-central-1.pooler.supabase.com:6543/postgres'
python -c "from app.config import get_settings as g; import re; print(re.sub(r':([^:@/]+)@', ':***@', g().DATABASE_URL))"
python cli.py backup --output donjondocs_prod.json
Remove-Item Env:\DATABASE_URL
```

*(macOS/Linux: `DATABASE_URL='...' python cli.py backup`.)*

**Supabase notes:** `app/database.py` automatically disables `asyncpg` statement caching (`statement_cache_size=0`, `prepared_statement_cache_size=0`) so PgBouncer transaction pooling (port `6543`) works without prepared-statement errors. Avoid appending `?sslmode=require` (asyncpg ignores libpq query params); if you encounter pooler issues during a bulk restore, switch to the direct/session connection URI (port `5432`).

### Restoring from a backup

Two atomic modes:

| Mode | Behavior |
|---|---|
| `merge` *(default)* | Upsert every row by primary key. Existing rows updated, new rows inserted, unrelated rows left untouched. |
| `replace` | Wipe all user-owned tables in FK-safe order (`character_addons` → user `global_*` → `characters` → `domain_shares` → `domain_cards` → `domains` → `creatures` → `combat_encounters` → `combat_encounter_groups` → `users`), then load fresh. Requires `--yes` or interactive confirmation. |

Always dry-run first:

```bash
python cli.py restore --input backups/donjondocs-20261205.json --dry-run
python cli.py restore --input backups/donjondocs-20261205.json
python cli.py restore --input backups/donjondocs-20261205.json --mode replace --yes
```

### Schema-version safety

Before writing any row, `restore_backup()` verifies:
1. **Alembic revision match** (override with `--force`).
2. **Character schemas** (`parse_character` across all 11 `SheetStyle` values).
3. **Combat encounter schemas** (`CombatEncounterState`).
4. **Domain stat pill schemas** (`DomainStatPill`).

Any validation error aborts cleanly with zero partial writes.

### Production rehearsal

Periodically verify a production backup against a throwaway SQLite file:

```bash
DATABASE_URL=sqlite+aiosqlite:///./rehearsal.db alembic upgrade head
DATABASE_URL=sqlite+aiosqlite:///./rehearsal.db python cli.py restore --input prod.json --mode replace --yes
rm rehearsal.db
```
