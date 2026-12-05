# RBAC & Authorization

- [Roles](#roles)
- [Authentication](#authentication)
- [Authorization rules](#authorization-rules)
- [Domains 4-tier sharing matrix](#domains-4-tier-sharing-matrix)
- [Custom global content](#custom-global-content)

## Roles

Defined in `app/user_roles.py` (`UserRole`, re-exported by `app/models/user.py`):

| Role | Capabilities |
| --- | --- |
| `admin` | Full access to all characters, creatures, combat encounters, and domains; user CRUD, global data reseed, and password-reauthenticated backup downloads at `/admin/users` |
| `premium` | Unlimited own characters, creatures, combat encounters, and domains |
| `standard` | Own resources only; hard cap of 25 characters per `create_character` |

### Promoting a user to Admin via CLI

```bash
python cli.py set-role --email you@example.com --role admin
```

Verify with `python cli.py list-users`. Sign out and back in if an active browser session cached the old role.

## Authentication

Two parallel mechanisms backed by the same `users` table:

1. **NiceGUI UI session** — `app.storage.user["authenticated"]` is set on login. `app/ui/middleware.py::AuthMiddleware` redirects unauthenticated requests on non-public routes to `/login?redirect_to=...`.
2. **JWT HttpOnly cookie** — `/api/auth/login` sets an HttpOnly `access_token` cookie. `app/api/deps.py::get_current_user` decodes the JWT and loads the active `User` on every `/api/*` endpoint.

Public allow-list (`app/ui/middleware.py`): `/login`, `/register`, plus prefixes `/_nicegui`, `/api/`, `/_static`.

## Authorization rules

All authorization is enforced in `app/services/*` using `UserContext` (`app/user_context.py`). Services raise `ServiceError` subclasses (`CharacterServiceError`, `CreatureServiceError`, `CombatServiceError`, `DomainServiceError`, `DomainConflictError`, `UserServiceError`) carrying an explicit HTTP `status_code` (`400`, `403`, `404`, `409`), translated centrally by `service_error_handler` in `app/services/_errors.py`.

| Resource | Owner | Other standard/premium | Admin |
| --- | --- | --- | --- |
| **Characters, Allies & Notes** | Full CRUD | `403` | Full CRUD |
| **Creature Catalog** | Full CRUD + `is_public` toggle | Read / Copy / Export if `is_public=True`, else `403` | Full CRUD |
| **Combat Tracker & Adventures** | Full CRUD | `403` | Full CRUD |
| **Domains (Bastions/Strongholds/Towns)** | Full CRUD + sharing | See 4-tier matrix below | Full CRUD |
| **Admin Panel (`/admin/users`)** | — | `403` | Full access |

## Domains 4-tier sharing matrix

Domains (`app/services/domain_service.py::resolve_domain_access`) combine sheet-level `visibility` (`private` | `public_view`) with per-user `domain_shares` rows (`view` | `edit`):

| Access Level | Condition | View / Copy / Export | Edit Header, Stats & Cards | Manage Shares / Visibility / Delete Domain |
| --- | --- | --- | --- | --- |
| **Owner / Admin** | `owner_id == user.id` or `ADMIN` | Yes | Yes | Yes |
| **Editable by Invite** | `domain_shares.permission == "edit"` | Yes | Yes | No (`403`) |
| **Viewable by Invite** | `domain_shares.permission == "view"` | Yes | No (`403`) | No (`403`) |
| **Viewable by All** | `visibility == "public_view"` | Yes | No (`403`) | No (`403`) |
| **Private (Uninvited)** | `visibility == "private"` and no share row | No (`403`) | No (`403`) | No (`403`) |

Security invariants:
- Collaborator invites resolve users by exact case-insensitive username — user emails and account rosters are never exposed to non-admins.
- `shares` lists are only returned to owners/admins.
- Copying or importing a Creature or Domain always assigns `owner_id = caller`, resets visibility to private, and strips prior shares.

## Custom global content

All ten `global_*` tables scope user-created records cleanly:
- `owner_id IS NULL` → seeded from `data/`, visible to all users.
- `owner_id = <user.id>` → custom entry visible only to that user (and admins).

Lookup helpers in `app/services/global_items_service.py` filter `(owner_id IS NULL OR owner_id = :user_id)`.
