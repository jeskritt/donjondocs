# Deployment

- [Local development](#local-development)
- [Environment variables](#environment-variables)
- [Database migrations & seeding](#database-migrations--seeding)
- [Deploying to Render + Supabase (Free Tier)](#deploying-to-render--supabase-free-tier)
- [Self-hosting notes (systemd / reverse proxy)](#self-hosting-notes-systemd--reverse-proxy)
- [Updating content after launch](#updating-content-after-launch)

## Local development

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt   # for testing
cp .env.example .env                  # then set SECRET_KEY and STORAGE_SECRET
alembic upgrade head
python main.py                        # http://localhost:8080
```

> **Important:** Always launch DonjonDocs with `python main.py` (never bare `uvicorn main:app`), because NiceGUI starts uvicorn internally and wires its startup hook and static assets inside `ui.run()`.

## Environment variables

Required in production:

- `SECRET_KEY` — JWT signing key. Generate with `python -c "import secrets; print(secrets.token_urlsafe(64))"`.
- `STORAGE_SECRET` — Independent random string used for NiceGUI `app.storage.user` cookie signing. Must differ from `SECRET_KEY`; the app refuses to boot without it.
- `ALLOWED_HOSTS` — Comma-separated list of valid hostnames (e.g., `donjondocs.onrender.com,donjondocs.example.com`). When `DEBUG=false`, the app refuses to boot if empty or wildcarded (`*`).

Optional (have sane defaults):

- `DATABASE_URL` — default `sqlite+aiosqlite:///./donjondocs.db`. Set to `postgresql+asyncpg://user:pw@host:port/db` for PostgreSQL/Supabase.
- `DEBUG` — default `true` in `.env.example`; set `false` in production.
- `HSTS_ENABLED` — default `false`; set `true` behind HTTPS in production.
- `ALLOW_REGISTRATION` — default `true`. Set `false` to disable `/register`.
- `ACCESS_TOKEN_EXPIRE_MINUTES` — default `30`.
- `APP_NAME` — default `DonjonDocs`.
- `PORT` — HTTP listening port (default `8080`; Render sets this automatically).

## Database migrations & seeding

Alembic (`alembic/versions/`) owns the database schema for both SQLite and PostgreSQL. Always run migrations before booting a new version:

```bash
alembic upgrade head
```

On startup (`main.py`), if any of the six core global lookup tables (`global_class`, `global_skill`, `global_attribute`, `global_weapon`, `global_armor`, `global_item`) is empty, DonjonDocs automatically ingests the bundled `data/` JSON catalogs. For subsequent rulebook updates on an already-populated database, use the Admin Panel **Reseed Global Data** button or run `python -m app.cli.ingest data/`.

---

## Deploying to Render + Supabase (Free Tier)

### 1. Provision PostgreSQL on Supabase

1. Create a free project at [Supabase](https://supabase.com/) in the region closest to your Render service (matching regions dramatically reduces DB latency).
2. Open **Project Settings → Database → Connection string → URI**.
3. Check **Use connection pooling** (transaction pooler, port `6543`) and copy the URI.
4. Replace `postgresql://` with `postgresql+asyncpg://` and insert your database password:
   ```text
   postgresql+asyncpg://postgres.<project-ref>:<password>@aws-0-us-east-1.pooler.supabase.com:6543/postgres
   ```
   *(Note: `app/database.py` automatically disables asyncpg's prepared-statement cache when `asyncpg` is in `DATABASE_URL`, making it safe with Supabase PgBouncer transaction pooling out of the box.)*

### 2. Deploy the Web Service on Render

1. Connect your repository in [Render](https://render.com/) via **New + → Web Service**.
2. Configure:
   - **Region:** Same region as your Supabase project.
   - **Runtime:** Python 3 (Python 3.14 recommended).
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `alembic upgrade head && python main.py`
3. Set environment variables:
   - `DATABASE_URL` = your `postgresql+asyncpg://...` Supabase URI
   - `SECRET_KEY` = 64-byte random secret
   - `STORAGE_SECRET` = a **different** 64-byte random secret
   - `ALLOWED_HOSTS` = your Render hostname (e.g., `donjondocs-abcd.onrender.com`)
   - `DEBUG` = `false`
   - `HSTS_ENABLED` = `true`

> **Free-tier notes:** Render free instances sleep after 15 minutes of inactivity (first request takes ~30–50s to wake). Supabase free databases pause after 7 days of zero traffic.

---

## Self-hosting notes (systemd / reverse proxy)

- **Single worker only (`1` process):** NiceGUI's `app.storage.user`, SlowAPI rate limiting, `DebouncedSaver` pending-write barriers, and `DomainSyncHub` live collaboration broadcasts are in-process. Keep a single worker process unless those stores are moved to Redis.
- **Reverse proxy (nginx / Caddy):** Terminate TLS at the proxy and forward WebSocket `Upgrade` / `Connection` headers for NiceGUI.
- **Persistence:** Mount `donjondocs.db` (if using SQLite) and `backups/` on a persistent volume.

Minimal systemd unit:

```ini
[Service]
WorkingDirectory=/opt/donjondocs
EnvironmentFile=/opt/donjondocs/.env
ExecStart=/opt/donjondocs/.venv/bin/python /opt/donjondocs/main.py
Restart=always
```

---

## Updating content after launch

Startup auto-ingest only fires on an empty database. When a new release adds rulebook catalogs under `data/`:

1. **Recommended (Web UI):** Sign in as an admin, open **Admin → Admin Panel** (`/admin/users`), and click **Reseed Global Data**. This upserts all bundled `data/` JSON catalogs idempotently without touching any user-owned characters, creatures, encounters, or domains.
2. **CLI alternative:**
   - Inside Render Shell (when `DATABASE_URL` is already in env):
     ```bash
     python -m app.cli.ingest data/
     ```
   - From a local workstation targeting production (prefer Supabase's direct/session port `5432` if a bulk run ever hits pooler timeouts):
     ```powershell
     $env:DATABASE_URL = 'postgresql+asyncpg://...your-supabase-uri...'
     python -m app.cli.ingest data/
     ```
