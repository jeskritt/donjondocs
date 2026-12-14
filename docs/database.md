# Database

- [Engine](#engine)
- [Persistent tables](#persistent-tables)
- [ER diagram](#er-diagram)
- [JSON payload structures](#json-payload-structures)

## Engine

- **Dev:** `sqlite+aiosqlite:///./donjondocs.db` (default in `.env.example`).
- **Prod:** PostgreSQL via `postgresql+asyncpg://...` (`app/database.py` automatically disables asyncpg prepared-statement caches when `asyncpg` is present so Supabase PgBouncer transaction pooling on port `6543` works seamlessly).
- All sessions are async (`async_session_factory` in `app/database.py`, `service_session()` in `app/services/session.py`).
- Schema is owned by **Alembic** (`alembic/versions/`).

## Persistent tables

Tables mixing in `TimestampMixin` also carry `created_at` and `updated_at` (`DateTime(timezone=True)`).

| Table | Purpose | Key fields |
| --- | --- | --- |
| `users` | Accounts with RBAC | `id`, `username` (unique), `email` (unique), `hashed_password`, `role`, `is_active`, `last_login` |
| `characters` | Character sheets across all 11 `SheetStyle` values | `id`, `name`, `style` (enum), `owner_id` (FK users, CASCADE), `character_data` (JSON) |
| `character_allies` | Per-character allies, companions, vehicles, stat blocks | `id`, `character_id` (FK characters, CASCADE), `name`, `ally_type`, `body_md` |
| `character_notes` | Per-character Markdown session notes | `id`, `character_id` (FK characters, CASCADE), `title`, `body_md` |
| `character_cards` | Per-character modular card decks (Draw Steel, Daggerheart) | `id`, `character_id` (FK characters, CASCADE), `source_card_id`, `card_type`, `subtype`, `category`, `title`, `level`, `cost`, `tags` (JSON), `meta` (JSON), `body_md`, `zone`, `uses_current`, `uses_max`, `is_custom`, `sort_order` |
| `creatures` | Shared/private bestiary catalog | `id`, `owner_id` (FK users, CASCADE), `name`, `body_md`, `creature_type`, `size`, `challenge_rating`, `habitat`, `is_public`, `columns` (1 or 2) |
| `combat_encounter_groups` | Adventure folders grouping combat encounters | `id`, `owner_id` (FK users, CASCADE), `name`, `sort_order` |
| `combat_encounters` | Saved combat tracker encounters | `id`, `owner_id` (FK users, CASCADE), `group_id` (FK groups, SET NULL), `name`, `sort_order`, `system_style` (string), `state_data` (JSON) |
| `domains` | Bastion, Stronghold, Town, MCDM & Custom Domain headers | `id`, `owner_id` (FK users, CASCADE), `name`, `domain_type`, `location`, `owner_display`, `summary_md`, `header_stats` (JSON), `visibility` (`private`/`public_view`), `version` (OCC), `updated_by_id` (FK users, SET NULL) |
| `domain_card_groups` | Collapsible & custom card groups per Domain | `id`, `domain_id` (FK domains, CASCADE), `name`, `icon`, `sort_order` |
| `domain_cards` | Individual feature/facility/building/follower/unit cards | `id`, `domain_id` (FK domains, CASCADE), `group_id` (FK domain_card_groups, SET NULL), `title`, `category`, `level`, `cost`, `upkeep`, `quantity`, `status`, `body_md`, `sort_order`, `version` (OCC), `updated_by_id` (FK users, SET NULL) |
| `domain_shares` | Per-user collaborator invites on Domains | `id`, `domain_id` (FK domains, CASCADE), `user_id` (FK users, CASCADE), `permission` (`view`/`edit`), unique `(domain_id, user_id)` |
| `global_class` | Seeded & custom classes | `id`, `name`, `hit_dice`, `primary_ability`, `saving_throws`, `proficiencies`, `source`, `owner_id` (`NULL` = seeded) |
| `global_skill` | Seeded & custom skills | `id`, `name`, `attribute`, `example_uses`, `specialties`, `source`, `owner_id` |
| `global_attribute` | Seeded & custom attributes | `id`, `name`, `alias`, `description`, `source`, `owner_id` |
| `global_weapon` | Seeded & custom weapons | `id`, `name`, `type`, `damage`, `damage_type`, `range`, `weight`, `value`, `notes`, `effects`, `source`, `owner_id` |
| `global_armor` | Seeded & custom armor | `id`, `name`, `type`, `armor_class`, `base_ac`, `dex_cap`, `is_shield`, `strength_requirement`, `disadvantage_on_stealth`, `source`, `owner_id` |
| `global_item` | Seeded & custom gear/items/cyberware | `id`, `name`, `type`, `weight`, `value`, `effects`, `is_container`, `is_equipable`, `is_consumable`, `is_attunable`, `source`, `owner_id` |
| `global_ability` | Seeded & custom abilities, upgrades & Shadow Amps | `id`, `name`, `description`, `features`, `source`, `owner_id` |
| `global_combat_maneuver` | Seeded & custom A5e/Voidrunner maneuvers | `id`, `name`, `tradition`, `exertion`, `activation`, `tier`, `source`, `owner_id` |
| `global_spell` | Seeded & custom spells, hacks, exploits & psionics | `id`, `name`, `level`, `school`, `classes`, `casting_time`, `range`, `components`, `duration`, `ritual`, `concentration`, `source`, `owner_id` |
| `global_destiny` | Seeded & custom A5e destinies | `id`, `name`, `src_inspiration`, `inspiration_feat`, `fullfillment`, `source`, `owner_id` |
| `global_cards` | Seeded official & DM/3rd-party shared cards (Draw Steel, Daggerheart) | `id`, `source`, `card_type`, `subtype`, `category`, `title`, `level`, `cost`, `tags` (JSON), `meta` (JSON), `body_md`, `reference`, `owner_id` (`NULL` = official), `is_public` |

All eleven `global_*` tables are populated from JSON catalogs in `data/` via `app/cli/ingest.py` (`owner_id IS NULL`), while user-created custom entries set `owner_id = user.id` and are included in backups.

## ER diagram

```mermaid
erDiagram
  USER ||--o{ CHARACTER : owns
  CHARACTER ||--o{ CHARACTER_ALLY : has
  CHARACTER ||--o{ CHARACTER_NOTE : has
  CHARACTER ||--o{ CHARACTER_CARD : holds
  USER ||--o{ CREATURE : owns
  USER ||--o{ COMBAT_ENCOUNTER_GROUP : owns
  USER ||--o{ COMBAT_ENCOUNTER : owns
  COMBAT_ENCOUNTER_GROUP ||--o{ COMBAT_ENCOUNTER : groups
  USER ||--o{ DOMAIN : owns
  DOMAIN ||--o{ DOMAIN_CARD_GROUP : organizes
  DOMAIN_CARD_GROUP ||--o{ DOMAIN_CARD : groups
  DOMAIN ||--o{ DOMAIN_CARD : contains
  DOMAIN ||--o{ DOMAIN_SHARE : shared_with
  USER ||--o{ DOMAIN_SHARE : invited_to
  USER ||--o{ GLOBAL_TABLES : "owns custom (owner_id)"

  DOMAIN {
    string id PK
    string owner_id FK
    string name
    string domain_type
    string visibility
    int version
    json header_stats
  }
  DOMAIN_CARD_GROUP {
    string id PK
    string domain_id FK
    string name
    string icon
    int sort_order
  }
  DOMAIN_CARD {
    string id PK
    string domain_id FK
    string group_id FK "nullable"
    string title
    string category
    string level
    string cost
    int quantity
    string status
    int sort_order
    int version
  }
  DOMAIN_SHARE {
    string id PK
    string domain_id FK
    string user_id FK
    string permission
  }
```

## JSON payload structures

1. **`characters.character_data`:**
   - **5e-family systems** (`DND5E`, `DND5E_2024`, `A5E`, `UM5`, `VOIDRUNNER`, `SHADOWDARK`, `GENEFUNK`, `CARBON`) validate against `Character` (`app/schemas/char_sheet_specific.py`), including multiclass `classes`, `str_score`–`cha_score` (+ optional `vig_score`/`vigor_enabled` for UM5, `TEC`/`PEO` overrides for Carbon), `inventory` + `containers` + ammo tracking, `weapon_mastery_enabled` / `weapon_masteries_max`, `magic_resources` (`SLOTS`/`PERLEVEL`/`POINTS`/`SHADOWDARK`/`DARK`/`PSIONICS`), `spells`, `combat_maneuvers`, and stable UUID `.id` fields for drag-to-reorder.
   - **Shadowrun: Anarchy 2.0** (`SHADOWRUN_ANARCHY_2`) validates against `AnarchyCharacter` (`app/schemas/shadowrun_anarchy.py`) with 5 attributes, Edge, Essence, Nuyen, condition monitors, grouped skills with specializations/Risk Reduction, Shadow Amps, weapons/spells, and containers.
   - **Draw Steel** (`DRAW_STEEL`) validates against `DrawSteelCharacter` (`app/schemas/draw_steel.py`) with 5 characteristics, Potency, negative Dying Stamina, Recoveries, Heroic Resource, Surges, Kits/Modifiers, grouped skills, and Downtime Projects.
   - **Daggerheart** (`DAGGERHEART`) validates against `DaggerheartCharacter` (`app/schemas/daggerheart.py`) with 6 traits (and tier marks), upward-marked HP/Stress/Armor Slots, Hope & Scars, Proficiency, Active/Inventory Weapons, Active Armor, abstract Gold (`coins`/`handfuls`/`bags`/`chests`), Experiences, Class Resource, and optional Ranger Companion.
2. **`combat_encounters.state_data`:** Validates against `CombatEncounterState` (`app/schemas/combat.py`) holding `mode` (`setup`/`play`), `round`, `active_slot_id`, `initiative_groups`, `combatants` (HP or SRA2 wound monitors, conditions with durations, concentration, keep/hidden flags, linked character/creature IDs, stat block Markdown).
3. **`domains.header_stats`:** Validates as `list[DomainStatPill]` (`app/schemas/domain.py`), where each pill stores `{id, label, value, kind: "text"|"counter", unit}`.
